from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from .auth import require
from .db import get_db

r = APIRouter()
staff = require("reviewer", "super_admin")
Category = Literal["food", "sight", "hotel", "experience"]
# 坐标统一按 WGS84 存储，前端按地图供应商要求转换
COLS = """p.id,p.city_id,p.category,p.name_zh,p.name_en,p.address_zh,p.address_en,p.price_level,p.source,p.verified_at,
  ST_Y(p.location::geometry) AS lat, ST_X(p.location::geometry) AS lng"""

class PlaceIn(BaseModel):
    city_id: UUID
    category: Category
    name_zh: str = Field(min_length=1, max_length=120)
    name_en: str | None = None
    address_zh: str = Field(min_length=1, max_length=250)
    address_en: str | None = None
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    source: str = Field(min_length=1)
    price_level: int | None = Field(None, ge=1, le=4)

class PlaceStatus(BaseModel):
    status: Literal["pending", "published", "closed"]
    reason: str = Field(min_length=1)

@r.get("/cities")
def cities(db=Depends(get_db)):
    return db.execute("SELECT id,name_zh,name_en FROM cities WHERE status='active'").fetchall()

@r.get("/places")
def search(city_id: UUID | None = None, category: Category | None = None, q: str | None = None,
           lat: float | None = Query(None, ge=-90, le=90), lng: float | None = Query(None, ge=-180, le=180),
           radius_m: int = Query(2000, ge=100, le=50000), limit: int = Query(20, ge=1, le=100),
           offset: int = Query(0, ge=0), db=Depends(get_db)):
    if (lat is None) != (lng is None):
        raise HTTPException(422, "lat_lng_together")
    point = "ST_SetSRID(ST_MakePoint(%(lng)s::float8,%(lat)s::float8),4326)::geography"
    near = f"AND ST_DWithin(p.location,{point},%(radius)s)" if lat is not None else ""
    order = f"ST_Distance(p.location,{point})," if lat is not None else ""
    return db.execute(f"""SELECT {COLS} FROM places p WHERE p.status='published'
        AND (%(city)s::uuid IS NULL OR p.city_id=%(city)s) AND (%(cat)s::text IS NULL OR p.category=%(cat)s)
        AND (%(q)s::text IS NULL OR strpos(lower(concat_ws(' ',p.name_zh,p.name_en,array_to_string(p.aliases,' '))),lower(%(q)s))>0)
        {near} ORDER BY {order} p.name_zh, p.id LIMIT %(limit)s OFFSET %(offset)s""",
        dict(city=city_id, cat=category, q=q, lat=lat, lng=lng, radius=radius_m, limit=limit, offset=offset)).fetchall()

@r.get("/places/{place_id}")
def detail(place_id: UUID, db=Depends(get_db)):
    p = db.execute(f"SELECT {COLS} FROM places p WHERE p.id=%s AND p.status='published'", (place_id,)).fetchone()
    if not p:
        raise HTTPException(404, "not_found")
    p["translations"] = db.execute("SELECT language,description,opening_hours_text FROM place_translations WHERE place_id=%s", (place_id,)).fetchall()
    p["attributes"] = db.execute("SELECT key,value,verified_at FROM place_attributes WHERE place_id=%s", (place_id,)).fetchall()
    p["posts"] = db.execute("""SELECT DISTINCT o.id,o.title,o.language FROM posts o JOIN post_places x ON x.post_id=o.id
        WHERE x.place_id=%s AND o.status='published' AND o.visibility='public' AND o.deleted_at IS NULL""", (place_id,)).fetchall()
    return p

@r.post("/admin/places", status_code=201)
def create(body: PlaceIn, _=Depends(staff), db=Depends(get_db)):
    if not db.execute("SELECT 1 FROM cities WHERE id=%s", (body.city_id,)).fetchone():
        raise HTTPException(422, "unknown_city")
    return db.execute("""INSERT INTO places(city_id,category,name_zh,name_en,address_zh,address_en,location,source,price_level)
        VALUES(%(city_id)s,%(category)s,%(name_zh)s,%(name_en)s,%(address_zh)s,%(address_en)s,
        ST_SetSRID(ST_MakePoint(%(lng)s,%(lat)s),4326)::geography,%(source)s,%(price_level)s) RETURNING id""", body.model_dump()).fetchone()

@r.post("/admin/places/{place_id}/status", status_code=204)
def set_status(place_id: UUID, body: PlaceStatus, user=Depends(staff), db=Depends(get_db)):
    with db.transaction():
        if not db.execute("UPDATE places SET status=%s, verified_at=CASE WHEN %s='published' THEN now() ELSE verified_at END WHERE id=%s",
                          (body.status, body.status, place_id)).rowcount:
            raise HTTPException(404, "not_found")
        db.execute("INSERT INTO moderation_logs(target_type,target_id,moderator_id,action,reason) VALUES('place',%s,%s,%s,%s)",
                   (place_id, user["id"], body.status, body.reason))
