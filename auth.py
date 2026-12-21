import base64, hashlib, hmac, os, secrets, time
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)
router = APIRouter(prefix="/api/auth")
engine = None

class Login(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=6, max_length=100)

class Signup(Login):
    name: str = Field(min_length=1, max_length=50)

# We never store the real password, only a salted hash
def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${digest}"

# Token = data + signature. Without SECRET nobody can fake it
def sign(data):
    return hmac.new(SECRET.encode(), data.encode(), hashlib.sha256).hexdigest()

def make_token(email):
    data = base64.urlsafe_b64encode(f"{email}|{int(time.time()) + 86400}".encode()).decode()
    return f"{data}.{sign(data)}"

def find(email):
    with engine.connect() as db:
        return db.execute(text("SELECT email, name, password, role FROM users WHERE email=:e"),
                          {"e": email.lower()}).mappings().first()

def add(email, name, password, role):
    with engine.begin() as db:
        db.execute(text("INSERT INTO users (email, name, password, role) VALUES (:e, :n, :p, :r)"),
                   {"e": email.lower(), "n": name, "p": hash_password(password), "r": role})

def reply(user):
    return {"token": make_token(user["email"]),
            "user": {"email": user["email"], "name": user["name"], "role": user["role"]}}

def setup(db_engine):
    global engine
    engine = db_engine
    with engine.begin() as db:
        db.execute(text("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, password TEXT, role TEXT)"))
    email, password = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
    if email and password and not find(email):
        add(email, "Admin", password, "admin")

@router.post("/signup")
def signup(body: Signup):
    try:
        add(body.email, body.name, body.password, "fan")  # signup can never create an admin
    except IntegrityError:
        raise HTTPException(409, "Email already registered")
    return reply(find(body.email))

@router.post("/login")
def login(body: Login):
    user = find(body.email)
    if not user or not hmac.compare_digest(user["password"], hash_password(body.password, user["password"].split("$")[0])):
        raise HTTPException(401, "Wrong email or password")
    return reply(user)

def current_user(authorization: str = Header("")):
    try:
        data, signature = authorization.removeprefix("Bearer ").split(".")
        if not hmac.compare_digest(signature, sign(data)):
            raise ValueError
        email, expires = base64.urlsafe_b64decode(data).decode().rsplit("|", 1)
        user = find(email)
        if user and int(expires) > time.time():
            return user
    except ValueError:
        pass
    raise HTTPException(401, "Please log in")

def admin_only(authorization: str = Header("")):
    user = current_user(authorization)
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only")
    return user
