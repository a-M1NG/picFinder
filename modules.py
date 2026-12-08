import io
import hashlib
import time
from flask import jsonify
from flask_login import UserMixin
import numpy as np
import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from PIL import Image
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Length
from flask_wtf import FlaskForm
import os
import configparser

config = configparser.ConfigParser()
# 读取配置文件, 先获取当前文件的绝对路径，然后获取当前文件的目录路径
config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.ini")
config.read(config_path)
# PostgreSQL 配置
DB_CONFIG = dict(config["DB_CONFIG"])
IMG_PER_PG = int(dict(config["IMAGE"])["per_page"])
TOP_K = int(dict(config["IMAGE"])["top_k"])
TOP_P = float(dict(config["IMAGE"])["top_p"])
EMBEDDING_DIM = 640
HF_CACHE_DIR = os.path.expanduser("~/.cache/huggingface/hub")
OPENCLIP_WEIGHTS = os.path.join(
    HF_CACHE_DIR, "vit_b_16_plus_240-laion400m_e32-699c4b84.pt"
)
IMAGE_EXTENSIONS = [
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".PNG",
    ".JPG",
    ".JPEG",
    ".WEBP",
    ".BMP",
]
IGNORE_GALLERIES_NAMES = [
    name.strip()
    for name in dict(config["IMAGE"]).get("ignored_galleries", "").split(",")
    if name.strip()
]


def get_db_connection():
    conn = psycopg.connect(**DB_CONFIG)
    register_vector(conn)
    return conn


try:
    conn = psycopg.connect(**DB_CONFIG)
    with conn.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        if cursor.fetchone() is None:
            print("pgvector 扩展未启用，请先执行 CREATE EXTENSION vector;")
            exit(1)
    conn.close()
except psycopg.Error as err:
    print(f"Error: {err}")
    print("请检查数据库配置是否正确")
    exit(1)


def normalize_embeddings(values):
    if isinstance(values, Vector):
        values = values.to_numpy()
    array = np.asarray(values, dtype=np.float32)
    if array.shape[-1] != EMBEDDING_DIM:
        raise ValueError(
            f"嵌入维度应为 {EMBEDDING_DIM}，实际为 {array.shape[-1]}"
        )
    norms = np.linalg.norm(array, axis=-1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("嵌入向量不能为零向量")
    return array / norms


def search_similar_images(vector, top_k):
    vector = normalize_embeddings(vector)
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('hnsw.ef_search', %s, true)",
                (str(max(top_k, 100)),),
            )
            cursor.execute(
                """
                SELECT id, 1 - (embedding <=> %s) AS score
                FROM image
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> %s
                LIMIT %s
                """,
                (vector, vector, top_k),
            )
            rows = cursor.fetchall()
    return [row[0] for row in rows], [float(row[1]) for row in rows]


# 用户表单
class LoginForm(FlaskForm):
    username = StringField(
        "Username", validators=[DataRequired(), Length(min=1, max=25)]
    )
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Login")


# 用户类
class User(UserMixin):
    def __init__(self, id, username, password_hash):
        self.id = id
        self.username = username
        self.password_hash = password_hash


class MImage:
    def __init__(self, filehash, tags, id, like=False):
        self.filehash = filehash
        self.tags = tags
        self.id = id
        self.like = like


def cached_response(response, seconds=3600 * 24):
    response.headers["Cache-Control"] = f"public, max-age={seconds}"  # 设置缓存时间
    return response


def is_phone(request):
    user_agent = request.headers.get("User-Agent", "").lower()
    # 检查用户代理中是否包含常见的手机标识
    mobile_agents = [
        "iphone",
        "ipad",
        "android",
        "mobile",
        "blackberry",
        "windows phone",
        "opera mini",
        "opera mobi",
    ]
    return any(agent in user_agent for agent in mobile_agents)


def ImageResizer(image_path, max_width=350, max_height=350, quality=85):
    """
    生成 WebP 格式的缩略图，自动处理透明度和优化压缩。

    参数:
        image_path (str): 原始图片路径
        max_width (int): 最大宽度
        max_height (int): 最大高度
        quality (int): WebP 压缩质量 (1-100)

    返回:
        (io.BytesIO, str): 图片二进制流和 MIME 类型
    """
    with Image.open(image_path) as img:
        # 计算缩放比例
        width, height = img.size
        ratio = min(max_width / width, max_height / height)
        new_width = int(width * ratio)
        new_height = int(height * ratio)

        # 高质量缩放
        img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

        # 检查透明度
        has_transparency = img.mode in ("RGBA", "LA") or (
            img.mode == "P" and "transparency" in img.info
        )

        # 转换为 WebP 兼容模式
        if has_transparency:
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")

        # 生成 WebP 二进制流
        img_io = io.BytesIO()
        img.save(
            img_io,
            "WEBP",
            quality=quality,
            method=6,  # 压缩方法 (0=fast, 6=slow but best)
            lossless=False,  # 启用有损压缩以减小体积
        )
        img_io.seek(0)

        return img_io, "image/webp"


def get_cache_image_path(image_hash, max_width=500, max_height=500):
    # 生成缩略图路径（格式: thumbs/1e/5c/1e5cxxxxxx.webp）
    if len(image_hash) < 4:
        return None
    thumb_dir = os.path.join(
        "static", "imgs", "thumbs", image_hash[:2], image_hash[2:4]
    )
    thumb_path = os.path.join(thumb_dir, f"{image_hash}.webp")

    # 如果缩略图已存在，直接发送
    if os.path.exists(thumb_path):
        return thumb_path

    # 缩略图不存在，生成并保存
    file_path = get_image_path_by_hash(image_hash)
    if not file_path:
        return None

    # 生成缩略图（建议用Pillow直接保存为WebP）
    from PIL import Image

    img = Image.open(file_path)
    img.thumbnail((max_width, max_height))

    # 确保目录存在
    os.makedirs(thumb_dir, exist_ok=True)

    # 保存为WebP（优化质量/大小）
    img.save(thumb_path, "WEBP", quality=95)

    return thumb_path


def get_image_path_by_id(image_id):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT filepath FROM image WHERE id = %s", (image_id,))
            return cursor.fetchone()[0]  # 返回图片路径


def get_image_hash_by_id(image_id):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT hash FROM image WHERE id = %s", (image_id,))
            result = cursor.fetchone()
    return result[0] if result else None  # 返回图片hash


def del_image_by_id(image_id):
    """
    Delete an image from the PostgreSQL database by its primary key ID.
    Does NOT delete the file from disk.
    CASCADE foreign keys handle cleanup of image_tag, gallery_image, user_liked.
    Returns True if the image was found and deleted, False if it did not exist.
    """
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT hash FROM image WHERE id = %s", (image_id,))
            row = cursor.fetchone()
            if not row:
                return False
            img_hash = row[0]
            # 删除缩略图
            if img_hash:
                thumb_path = get_cache_image_path(img_hash)
                if thumb_path and os.path.exists(thumb_path):
                    os.remove(thumb_path)
            cursor.execute("DELETE FROM image WHERE id = %s", (image_id,))
            return cursor.rowcount > 0


def calculate_image_hash(image_id):
    hash_object = hashlib.md5(str(image_id).encode())
    return hash_object.hexdigest()


def get_gallery_images_count(gallery_name):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM gallery_image gi "
                "JOIN gallery g ON gi.gallery_id = g.id WHERE g.name = %s",
                (gallery_name,),
            )
            return cursor.fetchone()[0]


def get_gallery_images(gallery_name, page, uid, per_page=30):
    offset = (page - 1) * per_page
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    i.hash,
                    i.id,
                    (SELECT string_agg(t.name, ',') FROM tag t
                     JOIN image_tag it ON t.id = it.tag_id
                     WHERE it.image_id = i.id) AS tags,
                    EXISTS (SELECT 1 FROM user_liked ul
                            WHERE ul.image_id = i.id AND ul.uid = %s) AS liked
                FROM image i
                JOIN gallery_image gi ON i.id = gi.image_id
                JOIN gallery g ON gi.gallery_id = g.id
                WHERE g.name = %s
                ORDER BY i.id
                LIMIT %s OFFSET %s
                """,
                (uid, gallery_name, per_page, offset),
            )
            results = cursor.fetchall()

    images = []
    for row in results:
        tags = row[2].split(",") if row[2] else []
        images.append(MImage(filehash=row[0], tags=tags, id=row[1], like=row[3]))
    return images


def get_all_images_count():
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM image")
            return cursor.fetchone()[0]


def get_all_images(page, uid, per_page=30):
    offset = (page - 1) * per_page
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    i.hash,
                    i.id,
                    (SELECT string_agg(t.name, ',') FROM tag t
                     JOIN image_tag it ON t.id = it.tag_id
                     WHERE it.image_id = i.id) AS tags,
                    EXISTS (SELECT 1 FROM user_liked ul
                            WHERE ul.image_id = i.id AND ul.uid = %s) AS liked
                FROM image i
                ORDER BY i.id
                LIMIT %s OFFSET %s
                """,
                (uid, per_page, offset),
            )
            results = cursor.fetchall()
    images = []
    for row in results:
        tags = row[2].split(",") if row[2] else []
        images.append(MImage(filehash=row[0], tags=tags, id=row[1], like=row[3]))
    return images


def get_uncategorized_images_count():
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM image i "
                "WHERE NOT EXISTS (SELECT 1 FROM gallery_image gi WHERE gi.image_id = i.id)"
            )
            return cursor.fetchone()[0]


def get_uncategorized_images(page, uid, per_page=30):
    offset = (page - 1) * per_page
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    i.hash,
                    i.id,
                    (SELECT string_agg(t.name, ',') FROM tag t
                     JOIN image_tag it ON t.id = it.tag_id
                     WHERE it.image_id = i.id) AS tags,
                    EXISTS (SELECT 1 FROM user_liked ul
                            WHERE ul.image_id = i.id AND ul.uid = %s) AS liked
                FROM image i
                WHERE NOT EXISTS (
                    SELECT 1 FROM gallery_image gi WHERE gi.image_id = i.id
                )
                ORDER BY i.id
                LIMIT %s OFFSET %s
                """,
                (uid, per_page, offset),
            )
            results = cursor.fetchall()
    images = []
    for row in results:
        tags = row[2].split(",") if row[2] else []
        images.append(MImage(filehash=row[0], tags=tags, id=row[1], like=row[3]))
    return images


def get_image_path_by_hash(image_hash):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT filepath FROM image WHERE hash = %s", (image_hash,))
            result = cursor.fetchone()
    return result[0] if result else None


def get_image_tags(image_hash):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT tag.name
                FROM tag
                JOIN image_tag ON tag.id = image_tag.tag_id
                JOIN image ON image_tag.image_id = image.id
                WHERE image.hash = %s
                """,
                (image_hash,),
            )
            tags = [row[0] for row in cursor.fetchall()]
    tags.sort()
    return tags


# 搜索图片函数
def search_images_by_tags(tags, exact_match):
    global EXACTMATCH
    EXACTMATCH = exact_match
    start_time = time.time()
    print(f"searching for tags: {tags}")
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            if exact_match:
                # 精确匹配标签
                placeholders = ", ".join(["%s"] * len(tags))
                query = f"""
                SELECT image.id, image.filepath
                FROM image
                JOIN image_tag ON image.id = image_tag.image_id
                JOIN tag ON image_tag.tag_id = tag.id
                WHERE tag.name IN ({placeholders})
                GROUP BY image.id, image.filepath
                HAVING COUNT(DISTINCT tag.id) = %s ORDER BY image.id;
                """
                cursor.execute(query, (*tags, len(tags)))
                print("exact match")
            else:
                # 模糊匹配标签
                exists_clauses = []
                like_patterns = []
                for tag in tags:
                    exists_clauses.append(
                        """
                        EXISTS (
                            SELECT 1
                            FROM image_tag
                            JOIN tag ON image_tag.tag_id = tag.id
                            WHERE image.id = image_tag.image_id
                            AND tag.name LIKE %s
                        )
                        """
                    )
                    like_patterns.append(f"%{tag}%")

                query = f"""
                    SELECT DISTINCT image.id, image.filepath
                    FROM image
                    WHERE {' AND '.join(exists_clauses)}
                    ORDER BY image.id;
                """
                cursor.execute(query, like_patterns)
                print("fuzzy match")

            results = cursor.fetchall()
    print(f"\n查询执行时间:{time.time()-start_time}")
    return [calculate_image_hash(row[1]) for row in results if os.path.exists(row[1])]


def get_image_id_by_hash(image_hash):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM image WHERE hash = %s", (image_hash,))
            result = cursor.fetchone()
    return result[0] if result else None


def fetch_user(username):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT uid, username, password_hash FROM users WHERE username = %s",
                (username,),
            )
            result = cursor.fetchone()
    return {"id": result[0], "username": result[1]}


