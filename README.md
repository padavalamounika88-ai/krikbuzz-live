# Krikbuzz Live
Real-time cricket match centre (FastAPI, WebSocket, Postgres, Groq).
Live: https://krikbuzz-live-q7ej.onrender.com

## Setup
    pip install -r requirements.txt
    python -m uvicorn main:app --reload
Open http://localhost:8000. Settings are listed in `.env.example`; also set `GROQ_API_KEY` for AI. Without `DATABASE_URL`, SQLite is used.

## Tests
    pip install -r requirements-dev.txt
    python -m pytest

## Test logins
- Fan: fan@test.com / test1234
- Admin: (add here)

## Feature status
- Done: auth and roles, live feed, WebSocket replay, predictions, leaderboard, chat, rate limit, moderation, AI commentary, Ask the match, tests.
- Limits: AI commentary replaces the template line only when the free AI quota allows. Ask the match covers the current innings. Only basic loading, error and accessibility states. No bonus or good-to-have features.

## AI usage log
- 21 Dec: Claude generated the simulator, API, WebSocket, page, login, predictions, chat, AI features, tests and these documents. I set up GitHub, Supabase, Render and Groq, and ran and tested the app.
