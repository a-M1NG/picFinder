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


