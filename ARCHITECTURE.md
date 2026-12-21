# Architecture

```mermaid
flowchart LR
  Fan[Browser] -- HTTP and WebSocket --> API[FastAPI on Render]
  Sim[Ball simulator] --> API
  API --> DB[(Supabase Postgres)]
  API --> AI[Groq LLM]
```

## Data model
- balls(match_id, seq, data): primary key (match_id, seq)
- users(email, name, password hash, role)
- predictions(email, match_id, innings, over_no, bucket, points): one per fan per over
- chat(created, match_id, email, name, message)

## Reconnect
The page remembers the last seq. The server first subscribes the fan to live balls, then sends stored balls after that seq, then live ones, skipping repeats. So nothing is lost in between.

## AI guardrails
Python calculates statistics; the model only words them. Answers with numbers not in the data are rejected. Commentary runs in the background, so it never delays the feed.

## Trade-offs and 100,000 fans
- One server holds connections and rate limits in memory: simple, but it is what breaks first.
- Next step: several servers with Redis pub/sub, one separate simulator, shared rate limits.
- Database calls for predictions and chat block the event loop; use an async driver.
- Only the latest 3000 balls are kept, to fit the free plan.
