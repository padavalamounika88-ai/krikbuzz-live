# Krikbuzz Live

## Run
    pip install -r requirements.txt
    uvicorn main:app --reload
Open http://localhost:8000

Online: set DATABASE_URL (see .env.example). Without it, a local SQLite file is used.

## Feature status
Done: demo match simulator, scoreboard, ball feed, WebSocket with replay.
Login with fan and admin roles. Done: predictions, leaderboard, chat, moderation, AI commentary, Ask the match, tests.

## AI usage log
- 21 Dec: Claude generated predictions and leaderboard.
