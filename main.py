import asyncio, json, os, random
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, WebSocket
import ai
import auth
import predictions
from fastapi.responses import FileResponse
from sqlalchemy import create_engine, text

# SQLite on your laptop, Postgres online (set DATABASE_URL)
engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///cricket.db"), pool_pre_ping=True)
with engine.begin() as db:
    db.execute(text("CREATE TABLE IF NOT EXISTS balls (match_id TEXT, seq INTEGER, data TEXT, PRIMARY KEY (match_id, seq))"))

auth.setup(engine)
ball_lock = asyncio.Lock()  # only one ball is created at a time
clients = {}  # match id -> one queue per connected fan
PLAYERS = ["Asha", "Ravi", "Kiran", "Meena", "Arjun", "Divya", "Sameer", "Neha", "Vikram", "Pooja", "Rahul"]
BOWLERS = ["Imran", "Joseph", "Harpreet", "Lokesh", "Manoj"]

def get_balls(match_id, since=0):
    with engine.connect() as db:
        rows = db.execute(text("SELECT data FROM balls WHERE match_id=:m AND seq>:s ORDER BY seq"),
                          {"m": match_id, "s": since})
        return [json.loads(r[0]) for r in rows]

def last_ball():
    with engine.connect() as db:
        row = db.execute(text("SELECT data FROM balls WHERE match_id='demo' ORDER BY seq DESC LIMIT 1")).first()
        return json.loads(row[0]) if row else None

def save(ball):
    with engine.begin() as db:
        db.execute(text("INSERT INTO balls VALUES ('demo', :s, :d)"), {"s": ball["seq"], "d": json.dumps(ball)})
        # keep the database small on a free plan
        db.execute(text("DELETE FROM balls WHERE seq < :old"), {"old": ball["seq"] - 3000})

def new_innings(number):
    return {"innings": number, "runs": 0, "wickets": 0, "legal": 0, "striker": 0, "partner": 1}

def next_ball(state, seq):
    if state["wickets"] == 10 or state["legal"] == 120:
        state = new_innings(state["innings"] + 1)
    s = dict(state)
    over, number = s["legal"] // 6, s["legal"] % 6 + 1
    batter, bowler = PLAYERS[s["striker"]], BOWLERS[over % 5]
    kind = random.choices(["0", "1", "2", "4", "6", "W", "wide"], [34, 36, 8, 11, 4, 4, 3])[0]
    wicket, extras = kind == "W", 1 if kind == "wide" else 0
    runs = 0 if kind in ("W", "wide") else int(kind)
    s["runs"] += runs + extras
    if not extras:            # a wide is not a legal ball
        s["legal"] += 1
    if wicket:
        s["wickets"] += 1
        s["striker"] = min(s["wickets"] + 1, 10)
    elif runs % 2:            # odd runs: batters swap ends
        s["striker"], s["partner"] = s["partner"], s["striker"]
    if not extras and s["legal"] % 6 == 0:  # end of over
        s["striker"], s["partner"] = s["partner"], s["striker"]
    what = "OUT!" if wicket else "wide" if extras else f"{runs} run(s)"
    ball = {"type": "ball", "seq": seq, "innings": s["innings"], "over": over, "ball": number,
            "batter": batter, "bowler": bowler, "runs": runs, "extras": extras, "wicket": wicket,
            "score": {"runs": s["runs"], "wickets": s["wickets"],
                      "overs": f"{s['legal'] // 6}.{s['legal'] % 6}",
                      "runRate": round(s["runs"] * 6 / s["legal"], 2) if s["legal"] else 0},
            "commentary": f"{bowler} to {batter}: {what}",  # AI replaces this later
            "state": s}
    return ball

predictions.setup(engine, ball_lock, last_ball)

ai.setup(engine, get_balls, clients)

async def bowl():
    async with ball_lock:
        last = await asyncio.to_thread(last_ball)
        state, seq = (last["state"], last["seq"]) if last else (new_innings(1), 0)
        ball = next_ball(state, seq + 1)
        await asyncio.to_thread(save, ball)
        if predictions.over_finished(ball):
            recent = await asyncio.to_thread(get_balls, "demo", ball["seq"] - 40)
            await asyncio.to_thread(predictions.score, ball, recent)
        for queue in list(clients.get("demo", ())):
            queue.put_nowait(ball)
        ai.start_commentary(ball)
        return ball

async def simulator():
    while True:
        try:
            await bowl()
        except Exception as error:
            print("simulator error:", error)
        await asyncio.sleep(2.5)

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(simulator())
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan)
app.include_router(auth.router)
app.include_router(ai.router)
app.include_router(predictions.router)

@app.post("/api/matches/{match_id}/simulate")
async def simulate(match_id: str, user=Depends(auth.admin_only)):
    return await bowl()

@app.get("/")
def home():
    return FileResponse("index.html")

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/matches")
def matches():
    last = last_ball()
    return [{"id": "demo", "name": "Demo XI Live", "status": "live", "lastSeq": last["seq"] if last else 0}]

@app.get("/api/matches/{match_id}/balls")
def balls(match_id: str, since: int = 0):
    return {"balls": get_balls(match_id, since)}

@app.websocket("/ws")
async def live(socket: WebSocket, matchId: str, since: int | None = None):
    await socket.accept()
    queue = asyncio.Queue()
    clients.setdefault(matchId, set()).add(queue)  # 1. start collecting live balls
    try:
        missed = [] if since is None else await asyncio.to_thread(get_balls, matchId, since)
        since = since or 0
        for ball in missed:  # 2. send missed balls
            await socket.send_json(ball)
            since = ball["seq"]
        while True:                                  # 3. send live balls, skip repeats
            ball = await queue.get()
            if ball["type"] != "ball":  # chat and AI commentary
                await socket.send_json(ball)
            elif ball["seq"] > since:
                await socket.send_json(ball)
                since = ball["seq"]
    except Exception:
        pass  # fan disconnected
    finally:
        clients[matchId].discard(queue)
