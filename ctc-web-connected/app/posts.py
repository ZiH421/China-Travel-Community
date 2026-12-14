from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from .auth import current_user, optional_user, require
from .db import get_db

r = APIRouter()
VISIBLE = "status='published' AND visibility='public' AND deleted_at IS NULL"

class PostPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=80)
    body: str | None = Field(None, min_length=1, max_length=20000)
    days: int | None = Field(None, ge=1, le=60)
    budget_cents: int | None = Field(None, ge=0, le=10**11)
    audience: str | None = Field(None, max_length=100)
    transport: str | None = Field(None, max_length=200)
    visibility: Literal["public", "private"] | None = None

class PostIn(PostPatch):
    city_id: UUID
    language: Literal["zh", "en"]
    title: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=20000)
    translation_of: UUID | None = None
    machine_translated: bool = False

class Stop(BaseModel):
    place_id: UUID
    note: str | None = Field(None, max_length=300)

class Decision(BaseModel):
    approve: bool
    reason: str = Field(min_length=1)

def owned(db, post_id, user):
    p = db.execute("SELECT * FROM posts WHERE id=%s AND author_id=%s AND deleted_at IS NULL FOR UPDATE", (post_id, user["id"])).fetchone()
    if not p:
        raise HTTPException(404, "not_found")
    return p

@r.post("/posts", status_code=201)
def create(body: PostIn, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        if not db.execute("SELECT 1 FROM cities WHERE id=%s", (body.city_id,)).fetchone():
            raise HTTPException(422, "unknown_city")
        data = body.model_dump(exclude_none=True)
        source = data.pop("translation_of", None)
        if source:
            old = owned(db, source, user)
            data["translation_group_id"] = old["translation_group_id"] or uuid4()
            db.execute("UPDATE posts SET translation_group_id=%s WHERE id=%s", (data["translation_group_id"], source))
        data["author_id"] = user["id"]
        cols = ",".join(data)  # 列名只来自模型字段
        vals = ",".join(f"%({k})s" for k in data)
        return db.execute(f"INSERT INTO posts({cols}) VALUES({vals}) RETURNING id,status", data).fetchone()

@r.get("/posts")
def search(city_id: UUID | None = None, language: Literal["zh", "en"] | None = None, q: str | None = None,
           limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), db=Depends(get_db)):
    return db.execute(f"""SELECT id,title,city_id,language,days,budget_cents,published_at FROM posts WHERE {VISIBLE}
        AND (%(c)s::uuid IS NULL OR city_id=%(c)s) AND (%(l)s::text IS NULL OR language::text=%(l)s)
        AND (%(q)s::text IS NULL OR strpos(lower(title||' '||body),lower(%(q)s))>0)
        ORDER BY published_at DESC, id LIMIT %(n)s OFFSET %(o)s""", dict(c=city_id, l=language, q=q, n=limit, o=offset)).fetchall()

@r.get("/me/posts")
def mine(user=Depends(current_user), db=Depends(get_db)):
    return db.execute("SELECT id,title,status,visibility,language FROM posts WHERE author_id=%s AND deleted_at IS NULL ORDER BY updated_at DESC", (user["id"],)).fetchall()

@r.get("/posts/{post_id}")
def detail(post_id: UUID, user=Depends(optional_user), db=Depends(get_db)):
    p = db.execute(f"SELECT *, ({VISIBLE}) AS is_public FROM posts WHERE id=%s AND deleted_at IS NULL", (post_id,)).fetchone()
    allowed = p and (p["is_public"] or user and (p["author_id"] == user["id"] or {"reviewer", "super_admin"} & set(user["roles"])))
    if not allowed:
        raise HTTPException(404, "not_found")
    p["stops"] = db.execute("""SELECT x.stop_order,x.note,l.id AS place_id,l.name_zh,l.name_en,
        ST_Y(l.location::geometry) AS lat, ST_X(l.location::geometry) AS lng
        FROM post_places x JOIN places l ON l.id=x.place_id WHERE x.post_id=%s AND l.status='published' ORDER BY x.stop_order""", (post_id,)).fetchall()
    return p

# 已发布的攻略一经修改就退回草稿，需重新审核
@r.patch("/posts/{post_id}", status_code=204)
def update(post_id: UUID, body: PostPatch, user=Depends(current_user), db=Depends(get_db)):
    data = body.model_dump(exclude_none=True)
    if not data:
        return
    with db.transaction():
        owned(db, post_id, user)
        sets = ",".join(f"{k}=%({k})s" for k in data)
        db.execute(f"UPDATE posts SET {sets},status='draft' WHERE id=%(id)s", {**data, "id": post_id})

@r.put("/posts/{post_id}/places", status_code=204)
def set_stops(post_id: UUID, stops: list[Stop], user=Depends(current_user), db=Depends(get_db)):
    if len(stops) > 50:
        raise HTTPException(422, "too_many_stops")
    with db.transaction():
        owned(db, post_id, user)
        db.execute("DELETE FROM post_places WHERE post_id=%s", (post_id,))
        for n, s in enumerate(stops, 1):
            if not db.execute("SELECT 1 FROM places WHERE id=%s AND status='published'", (s.place_id,)).fetchone():
                raise HTTPException(422, "unknown_place")
            db.execute("INSERT INTO post_places(post_id,place_id,stop_order,note) VALUES(%s,%s,%s,%s)", (post_id, s.place_id, n, s.note))
        db.execute("UPDATE posts SET status='draft' WHERE id=%s", (post_id,))

@r.post("/posts/{post_id}/submit", status_code=204)
def submit(post_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        if owned(db, post_id, user)["status"] not in ("draft", "rejected"):
            raise HTTPException(409, "invalid_status")
        db.execute("UPDATE posts SET status='pending' WHERE id=%s", (post_id,))

@r.delete("/posts/{post_id}", status_code=204)
def delete(post_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        owned(db, post_id, user)
        db.execute("UPDATE posts SET deleted_at=now() WHERE id=%s", (post_id,))

@r.post("/admin/posts/{post_id}/review", status_code=204)
def review(post_id: UUID, body: Decision, user=Depends(require("reviewer", "super_admin")), db=Depends(get_db)):
    status = "published" if body.approve else "rejected"
    with db.transaction():
        if not db.execute("""UPDATE posts SET status=%s, published_at=CASE WHEN %s THEN now() ELSE published_at END
                WHERE id=%s AND status='pending' AND deleted_at IS NULL""", (status, body.approve, post_id)).rowcount:
            raise HTTPException(409, "not_pending")
        db.execute("INSERT INTO moderation_logs(target_type,target_id,moderator_id,action,reason) VALUES('post',%s,%s,%s,%s)",
                   (post_id, user["id"], status, body.reason))

@r.get("/admin/posts")
def pending(_=Depends(require("reviewer", "super_admin")), db=Depends(get_db)):
    return db.execute("SELECT id,title,body FROM posts WHERE status='pending' AND deleted_at IS NULL ORDER BY updated_at LIMIT 100").fetchall()
