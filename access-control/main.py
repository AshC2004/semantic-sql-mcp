from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Header, HTTPException, Depends, Query
from pydantic import BaseModel
import db

app = FastAPI(title="Access Control Service", version="1.0.0")


@app.on_event("startup")
def startup():
    db.setup()


def resolve_user(x_api_key: str = Header(...)):
    user = db.get_user_by_key(x_api_key)
    if not user:
        raise HTTPException(401, "Invalid API key")
    return user


def require_admin(user=Depends(resolve_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin only")
    return user


@app.get("/me")
@app.get("/verify")
def me(user=Depends(resolve_user)):
    return {**user, "allowed_tables": db.allowed_tables(user)}


@app.get("/check")
def check(table: str = Query(...), user=Depends(resolve_user)):
    return {
        "table":   table,
        "allowed": db.can_access(user, table),
        "role":    user["role"],
        "team":    user["team"],
    }


@app.get("/users")
def list_users(user=Depends(require_admin)):
    return db.get_all_users()


class UserIn(BaseModel):
    username:  str
    full_name: str
    team:      str
    role:      str


@app.post("/users", status_code=201)
def create_user(body: UserIn, user=Depends(require_admin)):
    key = db.create_user(body.username, body.full_name, body.team, body.role)
    return {"username": body.username, "api_key": key}
