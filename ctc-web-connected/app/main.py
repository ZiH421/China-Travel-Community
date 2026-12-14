import logging, re
from typing import Literal
from uuid import UUID
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
from .auth import DUMMY, current_user, new_session, operator_member, ph, require, verify
from .db import get_db

log = logging.getLogger("ctc")
app = FastAPI(title="China Travel Community API")
POLICY_VERSION = "draft-1"

class Register(BaseModel):
    account: str = Field(max_length=254, description="邮箱或手机号（+国家码）")
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(min_length=1, max_length=40)
    language: Literal["zh", "en"] = "zh"
    accept_terms: Literal[True]

    @field_validator("account")
    @classmethod
    def valid_account(cls, v):
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+|\+\d{8,15}", v):
            raise ValueError("invalid email or phone")
        return v

class Login(BaseModel):
    account: str = Field(max_length=254)
    password: str = Field(max_length=128)

class Role(BaseModel):
    role: Literal["guide", "operator", "reviewer", "super_admin"]

@app.post("/auth/register", status_code=201)
def register(body: Register, db=Depends(get_db)):
    column = "email" if "@" in body.account else "phone"  # 只会是这两个固定列名
    try:
        with db.transaction():
            uid = db.execute(f"INSERT INTO users({column},password_hash) VALUES(%s,%s) RETURNING id",
                             (body.account, ph.hash(body.password))).fetchone()["id"]
            db.execute("INSERT INTO user_profiles(user_id,display_name,preferred_language) VALUES(%s,%s,%s)",
                       (uid, body.display_name, body.language))
            db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,'user')", (uid,))
            for policy in ("terms", "privacy"):
                db.execute("INSERT INTO consents(user_id,policy_type,version) VALUES(%s,%s,%s)", (uid, policy, POLICY_VERSION))
            return new_session(db, uid)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "account_exists")

@app.post("/auth/login")
def login(body: Login, db=Depends(get_db)):
    a = body.account.strip().lower()
    u = db.execute("""SELECT id,password_hash,coalesce(locked_until>now(),false) AS locked FROM users
                      WHERE (email=%s OR phone=%s) AND status='active' AND deleted_at IS NULL""", (a, a)).fetchone()
    ok = verify(u["password_hash"] if u else DUMMY, body.password)
    if not u or u["locked"] or not ok:
        if u and not u["locked"]:  # 连错 5 次锁 15 分钟
            db.execute("""UPDATE users SET failed_logins=(failed_logins+1)%%5,
                locked_until=CASE WHEN failed_logins>=4 THEN now()+interval '15 minutes' END WHERE id=%s""", (u["id"],))
        log.warning("login_failed user=%s", u["id"] if u else "unknown")
        raise HTTPException(401, "invalid_credentials")
    db.execute("UPDATE users SET failed_logins=0,locked_until=NULL WHERE id=%s", (u["id"],))
    return new_session(db, u["id"])

@app.post("/auth/logout", status_code=204)
def logout(user=Depends(current_user), db=Depends(get_db)):
    db.execute("DELETE FROM sessions WHERE id=%s", (user["session_id"],))

@app.get("/me")
def me(user=Depends(current_user), db=Depends(get_db)):
    p = db.execute("SELECT display_name,preferred_language FROM user_profiles WHERE user_id=%s", (user["id"],)).fetchone()
    return {"id": user["id"], "roles": user["roles"], **p}

@app.get("/operators/{operator_id}")
def my_operator(op=Depends(operator_member)):
    return op

@app.post("/admin/users/{user_id}/roles", status_code=204)
def grant_role(user_id: UUID, body: Role, admin=Depends(require("super_admin")), db=Depends(get_db)):
    try:
        with db.transaction():
            db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,%s) ON CONFLICT DO NOTHING", (user_id, body.role))
            db.execute("""INSERT INTO moderation_logs(target_type,target_id,moderator_id,action,reason)
                          VALUES('user',%s,%s,%s,'role granted by admin')""", (user_id, admin["id"], "grant:" + body.role))
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(404, "not_found")

@app.get("/admin/audit-logs")
def audit_logs(_=Depends(require("super_admin")), db=Depends(get_db)):
    return db.execute("SELECT * FROM moderation_logs ORDER BY created_at DESC LIMIT 100").fetchall()

from . import places, posts, trips
for module in (places, posts, trips):
    app.include_router(module.r)

import pathlib
from fastapi.staticfiles import StaticFiles
app.mount("/", StaticFiles(directory=pathlib.Path(__file__).parent.parent / "web", html=True), name="web")
