from app.db import connect
from tests.test_auth import c, signup

def test_content_flow():
    _, author, _ = signup()
    _, other, _ = signup()
    _, admin, admin_id = signup()
    with connect() as db:
        db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,'reviewer')", (admin_id,))
    city = c.get("/cities").json()[0]["id"]
    place = {"city_id": city, "category": "sight", "name_zh": "测试地点", "address_zh": "测试地址", "lat": 30.66, "lng": 104.06, "source": "test"}
    assert c.post("/admin/places", headers=author, json=place).status_code == 403
    pid = c.post("/admin/places", headers=admin, json=place).json()["id"]
    assert c.get(f"/places/{pid}").status_code == 404
    assert c.post(f"/admin/places/{pid}/status", headers=admin, json={"status": "published", "reason": "ok"}).status_code == 204
    near = c.get("/places", params={"lat": 30.66, "lng": 104.06, "q": "测试", "limit": 100}).json()
    assert pid in [x["id"] for x in near]

    post = c.post("/posts", headers=author, json={"city_id": city, "language": "zh", "title": "标题", "body": "正文"}).json()["id"]
    url = f"/posts/{post}"
    assert c.put(url + "/places", headers=author, json=[{"place_id": pid}]).status_code == 204
    assert c.get(url).status_code == 404
    assert c.patch(url, headers=other, json={"title": "x"}).status_code == 404
    assert c.post(url + "/submit", headers=author).status_code == 204
    assert c.post(f"/admin/posts/{post}/review", headers=admin, json={"approve": True, "reason": "ok"}).status_code == 204
    assert c.get(url).json()["stops"][0]["place_id"] == pid

    cid = c.post("/collections", headers=other, json={"title": "成都计划"}).json()["id"]
    trip = f"/collections/{cid}"
    for kind, i in (("place", pid), ("post", post)):
        assert c.post(trip + "/items", headers=other, json={"item_type": kind, "item_id": i}).status_code == 204
    assert c.get(trip, headers=author).status_code == 404
    ids = [x["id"] for x in c.get(trip, headers=other).json()["items"]]
    assert c.put(trip + "/order", headers=other, json=ids[::-1]).status_code == 204
    assert len(c.get(trip + "/route", headers=other).json()) == 1

    assert c.patch(url, headers=author, json={"title": "改过"}).status_code == 204
    assert c.get(url).status_code == 404
    assert len(c.get(trip, headers=other).json()["items"]) == 1
