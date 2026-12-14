import hashlib, secrets
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .db import get_db

ph = PasswordHasher()
DUMMY = ph.hash("dummy-password")  # 账号不存在时也做一次校验，避免按耗时猜账号
bearer = HTTPBearer(auto_error=False)
digest = lambda token: hashlib.sha256(token.encode()).hexdigest()

def verify(hashed, password):
    try:
        return ph.verify(hashed, password)
    except VerificationError:
        return False

def new_session(db, user_id):
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions(user_id,token_hash,expires_at) VALUES(%s,%s,now()+interval '7 days')", (user_id, digest(token)))
    return {"access_token": token, "token_type": "bearer"}

def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer), db=Depends(get_db)):
    row = cred and db.execute(
        """SELECT u.id, s.id AS session_id, array(SELECT role::text FROM user_roles r WHERE r.user_id=u.id) AS roles
           FROM sessions s JOIN users u ON u.id=s.user_id
           WHERE s.token_hash=%s AND s.expires_at>now() AND u.status='active' AND u.deleted_at IS NULL""",
        (digest(cred.credentials),)).fetchone()
    if not row:
        raise HTTPException(401, "not_authenticated")
    return row

def require(*roles):
    def check(user=Depends(current_user)):
        if not set(roles) & set(user["roles"]):
            raise HTTPException(403, "forbidden")
        return user
    return check

def operator_member(operator_id: str, user=Depends(require("operator")), db=Depends(get_db)):
    """经营主体隔离：必须是该主体成员，且主体已审核通过。"""
    row = db.execute(
        """SELECT o.id, o.legal_name FROM operators o JOIN operator_members m ON m.operator_id=o.id
           WHERE o.id::text=%s AND m.user_id=%s AND o.status='approved'""", (operator_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "not_found")  # 不暴露其他主体是否存在
    return row

def optional_user(cred: HTTPAuthorizationCredentials = Depends(bearer), db=Depends(get_db)):
    return current_user(cred, db) if cred else None
