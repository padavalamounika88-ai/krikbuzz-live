from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
import auth

router = APIRouter(prefix="/api/matches")
BUCKETS = ["0-5", "6-10", "11+"]
engine = lock = last_ball = None

class Prediction(BaseModel):
    innings: int
    over: int = Field(ge=0, le=19)  # same numbering as the ball data (first over is 0)
    bucket: str

def setup(db_engine, ball_lock, get_last_ball):
    global engine, lock, last_ball
    engine, lock, last_ball = db_engine, ball_lock, get_last_ball
    with engine.begin() as db:
        # PRIMARY KEY stops a fan predicting the same over twice
        db.execute(text("CREATE TABLE IF NOT EXISTS predictions (email TEXT, match_id TEXT, innings INTEGER, over_no INTEGER, bucket TEXT, points INTEGER DEFAULT 0, PRIMARY KEY (email, match_id, innings, over_no))"))

def innings_over(ball):
    return ball["state"]["wickets"] == 10 or ball["state"]["legal"] == 120

def next_over():
    ball = last_ball()
    if not ball:
        return (1, 0)
    if innings_over(ball):
        return (ball["innings"] + 1, 0)
    return (ball["innings"], ball["over"] + 1)

def over_finished(ball):
    legal = ball["state"]["legal"]
    return innings_over(ball) or (not ball["extras"] and legal % 6 == 0)

def score(ball, recent_balls):
    total = sum(b["runs"] + b["extras"] for b in recent_balls
                if b["innings"] == ball["innings"] and b["over"] == ball["over"])
    right = 0 if total <= 5 else 1 if total <= 10 else 2
    with engine.begin() as db:
        for i, bucket in enumerate(BUCKETS):
            points = {0: 10, 1: 3}.get(abs(i - right), 0)  # exact 10, neighbour 3
            db.execute(text("UPDATE predictions SET points=:p WHERE match_id='demo' AND innings=:i AND over_no=:o AND bucket=:b"),
                       {"p": points, "i": ball["innings"], "o": ball["over"], "b": bucket})

@router.post("/{match_id}/predictions")
async def predict(match_id: str, body: Prediction, user=Depends(auth.current_user)):
    if match_id != "demo":
        raise HTTPException(404, "Match not found")
    if body.bucket not in BUCKETS:
        raise HTTPException(422, "Bucket must be 0-5, 6-10 or 11+")
    async with lock:  # no ball can be bowled while we check and save
        if (body.innings, body.over) != next_over():
            raise HTTPException(409, "Predictions are open only for the next over")
        try:
            with engine.begin() as db:
                db.execute(text("INSERT INTO predictions (email, match_id, innings, over_no, bucket) VALUES (:e, :m, :i, :o, :b)"),
                           {"e": user["email"], "m": match_id, "i": body.innings, "o": body.over, "b": body.bucket})
        except IntegrityError:
            raise HTTPException(409, "You already predicted this over")
    return {"saved": True, "innings": body.innings, "over": body.over, "bucket": body.bucket}

@router.get("/{match_id}/leaderboard")
def leaderboard(match_id: str):
    with engine.connect() as db:
        rows = db.execute(text("SELECT u.name AS name, SUM(p.points) AS points FROM predictions p JOIN users u ON u.email=p.email WHERE p.match_id=:m GROUP BY u.email, u.name ORDER BY points DESC LIMIT 20"),
                          {"m": match_id}).mappings()
        return {"leaderboard": [dict(r) for r in rows]}
