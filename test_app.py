import os, tempfile, uuid
os.environ.update(DATABASE_URL="sqlite:///" + tempfile.mktemp(), ADMIN_EMAIL="admin@test.com", ADMIN_PASSWORD="admin123")
os.environ.pop("GROQ_API_KEY", None)
from fastapi.testclient import TestClient
import main

client = TestClient(main.app)  # the automatic simulator does not start here

def fan():
    body = {"email": f"{uuid.uuid4().hex}@test.com", "password": "secret123", "name": "Fan"}
    return {"Authorization": "Bearer " + client.post("/api/auth/signup", json=body).json()["token"]}

def admin():
    body = {"email": "admin@test.com", "password": "admin123"}
    return {"Authorization": "Bearer " + client.post("/api/auth/login", json=body).json()["token"]}

def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}

def test_only_admin_can_simulate():
    url = "/api/matches/demo/simulate"
    assert client.post(url).status_code == 401
    assert client.post(url, headers=fan()).status_code == 403
    assert client.post(url, headers=admin()).status_code == 200

def test_replay_after_seq():
    first = client.post("/api/matches/demo/simulate", headers=admin()).json()["seq"]
    client.post("/api/matches/demo/simulate", headers=admin())
    balls = client.get(f"/api/matches/demo/balls?since={first}").json()["balls"]
    assert [b["seq"] for b in balls] == [first + 1]
    with client.websocket_connect(f"/ws?matchId=demo&since={first}") as socket:
        assert socket.receive_json()["seq"] == first + 1

def test_wide_is_not_a_legal_ball(monkeypatch):
    monkeypatch.setattr(main.random, "choices", lambda *a: ["wide"])
    ball = main.next_ball(main.new_innings(1), 1)
    assert ball["state"]["legal"] == 0 and ball["score"]["runs"] == 1

def test_no_double_prediction():
    client.post("/api/matches/demo/simulate", headers=admin())
    last = main.last_ball()
    body = {"innings": last["innings"], "over": last["over"] + 1, "bucket": "6-10"}
    user = fan()
    url = "/api/matches/demo/predictions"
    assert client.post(url, json=body, headers=user).status_code == 200
    assert client.post(url, json=body, headers=user).status_code == 409

def test_chat_moderation_and_rate_limit():
    user = fan()
    url = "/api/matches/demo/chat"
    assert client.post(url, json={"text": "you idiot"}, headers=user).status_code == 422
    codes = [client.post(url, json={"text": "nice"}, headers=user).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 200, 429]

def test_ask_refuses_unknown():
    answer = client.post("/api/matches/demo/ask", json={"question": "Who wins the World Cup?"}).json()["answer"]
    assert "can't answer" in answer
