import io
import os
import re
import sys
import urllib.parse

import psycopg
from flask_bcrypt import generate_password_hash
from pgvector.psycopg import register_vector
from PIL import Image
from psycopg.rows import dict_row

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
os.chdir(PROJECT_ROOT)

import app as application
import modules

TEST_USER = "__pgsql_test_user__"
TEST_USER_2 = "__pgsql_test_user_2__"
TEST_PASSWORD = "pgsql-test-password"
TEST_TAG = "__pgsql_test_tag__"
TEST_GALLERY = "__pgsql_test_gallery__"
UPLOAD_NAMES = [
    "pgsql_test_upload",
    "pgsql_test_batch_a",
    "pgsql_test_batch_b",
]


def test_connection():
    conn = psycopg.connect(**modules.DB_CONFIG, row_factory=dict_row)
    register_vector(conn)
    return conn


def fetch_one(sql, params=()):
    with test_connection() as conn:
        return conn.execute(sql, params).fetchone()


def fetch_all(sql, params=()):
    with test_connection() as conn:
        return conn.execute(sql, params).fetchall()


def execute(sql, params=()):
    with test_connection() as conn:
        conn.execute(sql, params)


def make_test_user():
    execute("DELETE FROM users WHERE username = %s", (TEST_USER,))
    password_hash = generate_password_hash(TEST_PASSWORD).decode("utf-8")
    row = fetch_one(
        "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING uid",
        (TEST_USER, password_hash),
    )
    return row["uid"]


def login(client):
    page = client.get("/login")
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.get_data(as_text=True))
    assert match, "登录页没有找到 CSRF token"
    response = client.post(
        "/login",
        data={
            "csrf_token": match.group(1),
            "username": TEST_USER,
            "password": TEST_PASSWORD,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302, response.status_code
    assert response.headers["Location"].endswith("/")


def make_jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (220, 30, 30)).save(buffer, format="JPEG")
    buffer.seek(0)
    return buffer


def upload_one(client, name):
    response = client.post(
        "/upload_images",
        data={"images": (make_jpeg(), f"{name}.jpg")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert data["status"] == "success", data
    row = fetch_one(
        "SELECT id, hash, embedding IS NOT NULL AS has_embedding FROM image "
        "WHERE filepath = %s",
        (f"./upload/{name}.jpg",),
    )
    assert row, f"上传后数据库中没有 {name}"
    assert row["has_embedding"], f"{name} 没有写入 embedding"
    return row["id"], row["hash"]


def cleanup(client=None):
    if client is not None:
        try:
            client.get("/logout")
        except Exception:
            pass
    for name in UPLOAD_NAMES:
        execute("DELETE FROM image WHERE filepath = %s", (f"./upload/{name}.jpg",))
        path = os.path.join(PROJECT_ROOT, "upload", f"{name}.jpg")
        if os.path.exists(path):
            os.remove(path)
    execute("DELETE FROM tag WHERE name = %s", (TEST_TAG,))
    execute(
        "DELETE FROM gallery WHERE name = %s OR name = %s",
        (TEST_GALLERY, TEST_GALLERY + "_renamed"),
    )
    execute("DELETE FROM users WHERE username = %s OR username = %s", (TEST_USER, TEST_USER_2))


def test_schema():
    version = fetch_one(
        "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
    )["extversion"]
    assert version == "1.0.0", version
    column_type = fetch_one(
        "SELECT format_type(atttypid, atttypmod) AS t FROM pg_attribute "
        "WHERE attrelid = 'image'::regclass AND attname = 'embedding'"
    )["t"]
    assert column_type == "vector(640)", column_type
    index = fetch_one(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'image' "
        "AND indexname = 'image_embedding_hnsw_idx'"
    )
    assert index, "缺少 image_embedding_hnsw_idx"
    print("schema ok")


def test_pages(client):
    response = client.get("/")
    assert response.status_code == 200
    response = client.get("/gallery/")
    assert response.status_code == 200
    response = client.get("/api/galleries")
    assert response.status_code == 200
    galleries = response.get_json()["galleries"]
    names = {gallery["name"] for gallery in galleries}
    assert "animals" in names and "computer" in names, names
    response = client.get("/gallery-所有图片/")
    assert response.status_code == 200
    first = fetch_one("SELECT hash FROM image ORDER BY id LIMIT 1")
    assert first["hash"] in response.get_data(as_text=True)
    response = client.get("/gallery-computer/")
    assert response.status_code == 200
    print("pages ok")


def test_image_endpoints(client):
    first = fetch_one("SELECT id, hash FROM image ORDER BY id LIMIT 1")
    response = client.get(f"/images/{first['hash']}/")
    assert response.status_code == 200
    assert response.mimetype == "image/webp"
    response = client.get(f"/original/{first['hash']}/")
    assert response.status_code == 200
    response = client.get(f"/get_image_tags/{first['hash']}/")
    assert response.status_code == 200
    tags = response.get_json()["tags"]
    assert tags
    print("image endpoints ok")
    return first, tags


def test_tag_search(client, first, tags):
    query = urllib.parse.urlencode({"tags": tags[0], "exact_match": "on"})
    response = client.get(f"/search/?{query}")
    assert response.status_code == 200
    assert first["hash"] in response.get_data(as_text=True)
    query = urllib.parse.urlencode({"tags": tags[0][:4]})
    response = client.get(f"/search/?{query}")
    assert response.status_code == 200
    print("tag search ok")


def test_tag_crud(client, first):
    response = client.post(
        "/add_tag", json={"image_id": first["id"], "tag": TEST_TAG}
    )
    assert response.get_json()["success"], response.get_json()
    tags = client.get(f"/get_image_tags/{first['hash']}/").get_json()["tags"]
    assert TEST_TAG in tags
    response = client.post(
        "/remove_tag", json={"image_id": first["id"], "tag": TEST_TAG}
    )
    assert response.get_json()["success"], response.get_json()
    tags = client.get(f"/get_image_tags/{first['hash']}/").get_json()["tags"]
    assert TEST_TAG not in tags
    print("tag crud ok")


def test_like(client, first):
    response = client.post("/toggle_like", json={"image_id": first["id"]})
    assert response.get_json()["success"]
    assert fetch_one(
        "SELECT 1 FROM user_liked WHERE image_id = %s", (first["id"],)
    )
    response = client.post("/toggle_like", json={"image_id": first["id"]})
    assert response.get_json()["success"]
    assert not fetch_one(
        "SELECT 1 FROM user_liked WHERE image_id = %s", (first["id"],)
    )
    ids = [row["id"] for row in fetch_all("SELECT id FROM image ORDER BY id LIMIT 3")]
    response = client.post("/batch_toggle_like", json={"image_ids": ids})
    assert response.get_json()["count"] == 3, response.get_json()
    execute("DELETE FROM user_liked WHERE image_id = ANY(%s)", (ids,))
    print("like ok")


def test_gallery_crud(client, first):
    response = client.post("/create_gallery", json={"name": TEST_GALLERY})
    assert response.get_json()["success"], response.get_json()
    ids = [row["id"] for row in fetch_all("SELECT id FROM image ORDER BY id LIMIT 3")]
    response = client.post(
        "/batch_add_to_gallery",
        json={"image_ids": ids, "gallery_name": TEST_GALLERY},
    )
    assert response.get_json()["count"] == 3, response.get_json()
    response = client.post(
        "/set_gallery_cover",
        json={"image_id": first["id"], "gallery_name": TEST_GALLERY},
    )
    assert response.get_json()["success"], response.get_json()
    response = client.get(f"/gallery-{TEST_GALLERY}/")
    assert response.status_code == 200
    response = client.post(
        "/batch_remove_from_gallery",
        json={"image_ids": ids, "gallery_name": TEST_GALLERY},
    )
    assert response.get_json()["count"] == 3, response.get_json()
    new_name = TEST_GALLERY + "_renamed"
    response = client.post(
        "/rename_gallery", json={"old_name": TEST_GALLERY, "new_name": new_name}
    )
    assert response.get_json()["success"], response.get_json()
    response = client.post("/delete_gallery", json={"gallery_name": new_name})
    assert response.get_json()["success"], response.get_json()
    assert not fetch_one(
        "SELECT 1 FROM gallery WHERE name = %s OR name = %s",
        (TEST_GALLERY, new_name),
    )
    print("gallery crud ok")


def test_upload_search_delete(client):
    image_id, image_hash = upload_one(client, UPLOAD_NAMES[0])
    embedding = fetch_one("SELECT embedding FROM image WHERE id = %s", (image_id,))[
        "embedding"
    ]
    ids, scores = modules.search_similar_images(embedding, 5)
    assert image_id in ids, (ids, scores)
    response = client.get(f"/gallery-上传图片/")
    assert response.status_code == 200
    assert image_hash in response.get_data(as_text=True)
    response = client.post(
        "/search_img",
        data={"image": (make_jpeg(), "query.jpg")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert image_hash in response.get_data(as_text=True)
    response = client.get("/search/?tags=" + urllib.parse.quote("红色方块") + "&nlp_match=on")
    assert response.status_code == 200
    response = client.post("/delete_image", json={"image_id": image_id})
    assert response.get_json()["success"], response.get_json()
    assert not fetch_one("SELECT 1 FROM image WHERE id = %s", (image_id,))
    print("upload/search/delete ok")


def test_batch_delete(client):
    ids = [upload_one(client, name)[0] for name in UPLOAD_NAMES[1:]]
    response = client.post("/batch_delete_image", json={"image_ids": ids})
    assert response.get_json()["count"] == 2, response.get_json()
    assert not fetch_all("SELECT id FROM image WHERE id = ANY(%s)", (ids,))
    print("batch delete ok")


def test_admin(client):
    response = client.get("/admin")
    assert response.status_code == 200
    username = TEST_USER_2
    response = client.post(
        "/register", json={"username": username, "password": "another-password"}
    )
    assert response.get_json()["success"], response.get_json()
    user = fetch_one("SELECT uid FROM users WHERE username = %s", (username,))
    assert user, "注册的用户没有写入 users 表"
    response = client.post("/delete_user", json={"user_id": user["uid"]})
    assert response.get_json()["success"], response.get_json()
    assert not fetch_one("SELECT 1 FROM users WHERE username = %s", (username,))
    print("admin ok")


def main():
    cleanup()
    make_test_user()
    client = application.app.test_client()
    try:
        login(client)
        test_schema()
        test_pages(client)
        first, tags = test_image_endpoints(client)
        test_tag_search(client, first, tags)
        test_tag_crud(client, first)
        test_like(client, first)
        test_gallery_crud(client, first)
        test_upload_search_delete(client)
        test_batch_delete(client)
        test_admin(client)
        print("全部测试通过")
    finally:
        cleanup(client)


if __name__ == "__main__":
    main()
