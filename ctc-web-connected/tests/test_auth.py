import uuid
from fastapi.testclient import TestClient
from app.db import connect
from app.main import app

c = TestClient(app)

def signup():
    a = f"{uuid.uuid4().hex}@example.com"
    r = c.post("/auth/register", json={"account": a, "password": "correct-horse-1", "display_name": "T", "accept_terms": True})
    assert r.status_code == 201, r.text
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    return a, h, c.get("/me", headers=h).json()["id"]

def test_register_login_logout():
    a, h, _ = signup()
    assert c.post("/auth/login", json={"account": a.upper(), "password": "correct-horse-1"}).status_code == 200
    assert c.post("/auth/logout", headers=h).status_code == 204
    assert c.get("/me", headers=h).status_code == 401

def test_lockout():
    a, _, _ = signup()
    for _ in range(5):
        c.post("/auth/login", json={"account": a, "password": "wrong"})
    assert c.post("/auth/login", json={"account": a, "password": "correct-horse-1"}).status_code == 401

def test_isolation():
    _, h1, u1 = signup()
    _, h2, u2 = signup()
    assert c.post(f"/admin/users/{u1}/roles", headers=h1, json={"role": "super_admin"}).status_code == 403
    with connect() as db:
        ops = []
        for u in (u1, u2):
            o = db.execute("INSERT INTO operators(legal_name,credit_code,business_type,contact,address,status) VALUES('测试主体',%s,'t','t','t','approved') RETURNING id", (uuid.uuid4().hex,)).fetchone()["id"]
            db.execute("INSERT INTO operator_members(operator_id,user_id,member_role) VALUES(%s,%s,'owner')", (o, u))
            db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,'operator')", (u,))
            ops.append(o)
    assert c.get(f"/operators/{ops[0]}", headers=h1).status_code == 200
    assert c.get(f"/operators/{ops[0]}", headers=h2).status_code == 404
