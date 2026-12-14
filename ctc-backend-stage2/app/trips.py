from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from .auth import current_user
from .db import get_db
from .posts import VISIBLE

r = APIRouter(prefix="/collections")

class TripIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    city_id: UUID | None = None

class Item(BaseModel):
    item_type: Literal["post", "place"]
    item_id: UUID

def owned(db, cid, user):
    c = db.execute("SELECT id,title,city_id FROM collections WHERE id=%s AND user_id=%s FOR UPDATE", (cid, user["id"])).fetchone()
    if not c:
        raise HTTPException(404, "not_found")
    return c

def items(db, cid):
    # 已下架或转为私密的内容不再返回
    return db.execute(f"""SELECT i.id,i.item_type,i.item_id,coalesce(p.name_zh,o.title) AS title,
          ST_Y(p.location::geometry) AS lat, ST_X(p.location::geometry) AS lng
        FROM collection_items i
        LEFT JOIN places p ON i.item_type='place' AND p.id=i.item_id AND p.status='published'
        LEFT JOIN (SELECT id,title FROM posts WHERE {VISIBLE}) o ON i.item_type='post' AND o.id=i.item_id
        WHERE i.collection_id=%s AND (p.id IS NOT NULL OR o.id IS NOT NULL) ORDER BY i.sort_order,i.created_at""", (cid,)).fetchall()

@r.post("", status_code=201)
def create(body: TripIn, user=Depends(current_user), db=Depends(get_db)):
    if body.city_id and not db.execute("SELECT 1 FROM cities WHERE id=%s", (body.city_id,)).fetchone():
        raise HTTPException(422, "unknown_city")
    return db.execute("INSERT INTO collections(user_id,title,city_id) VALUES(%s,%s,%s) RETURNING id", (user["id"], body.title, body.city_id)).fetchone()

@r.get("")
def listing(user=Depends(current_user), db=Depends(get_db)):
    return db.execute("SELECT id,title,city_id FROM collections WHERE user_id=%s ORDER BY updated_at DESC", (user["id"],)).fetchall()

@r.get("/{cid}")
def detail(cid: UUID, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        return {**owned(db, cid, user), "items": items(db, cid)}

@r.delete("/{cid}", status_code=204)
def delete(cid: UUID, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        owned(db, cid, user)
        db.execute("DELETE FROM collections WHERE id=%s", (cid,))

@r.post("/{cid}/items", status_code=204)
def add(cid: UUID, body: Item, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        owned(db, cid, user)
        sql = ("SELECT 1 FROM places WHERE id=%s AND status='published'" if body.item_type == "place"
               else f"SELECT 1 FROM posts WHERE id=%s AND {VISIBLE}")
        if not db.execute(sql, (body.item_id,)).fetchone():
            raise HTTPException(422, "unknown_item")
        db.execute("""INSERT INTO collection_items(collection_id,item_type,item_id,sort_order)
            SELECT %s,%s,%s,coalesce(max(sort_order),0)+1 FROM collection_items WHERE collection_id=%s
            ON CONFLICT(collection_id,item_type,item_id) DO NOTHING""", (cid, body.item_type, body.item_id, cid))

@r.delete("/{cid}/items/{item_row}", status_code=204)
def remove(cid: UUID, item_row: UUID, user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        owned(db, cid, user)
        db.execute("DELETE FROM collection_items WHERE id=%s AND collection_id=%s", (item_row, cid))

@r.put("/{cid}/order", status_code=204)
def reorder(cid: UUID, ids: list[UUID], user=Depends(current_user), db=Depends(get_db)):
    with db.transaction():
        owned(db, cid, user)
        current = {x["id"] for x in items(db, cid)}
        if len(ids) != len(current) or set(ids) != current:
            raise HTTPException(422, "ids_must_match_items")
        for n, i in enumerate(ids, 1):
            db.execute("UPDATE collection_items SET sort_order=%s WHERE id=%s", (n, i))

@r.get("/{cid}/route")
def route(cid: UUID, user=Depends(current_user), db=Depends(get_db)):
    """按收藏顺序返回地点坐标（不含路线规划），并记录北极星指标所需事件。"""
    with db.transaction():
        owned(db, cid, user)
        stops = [x for x in items(db, cid) if x["item_type"] == "place"]
        db.execute("INSERT INTO events(user_id,session_id,name,target_id) VALUES(%s,%s,'view_route',%s)",
                   (user["id"], str(user["session_id"]), cid))
        return stops
