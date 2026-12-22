# PicSearcher — Knowledge Base

**Generated:** 2026-07-02
**Stack:** Flask 3.1 + Jinja2 + Tailwind CSS 3 + PostgreSQL 18 + pgvector + CLIP

## OVERVIEW

Web-based image search engine using CLIP embeddings (text + image). Image metadata, tags, galleries, and 640 维嵌入统一存放在 PostgreSQL，检索由 pgvector 的 HNSW 索引完成。支持标签精确/模糊搜索、自然语言搜索（M-CLIP）和图片相似搜索（OpenCLIP）。

## STRUCTURE

```
PicSearcher/
├── app.py                 # Flask 入口：路由、CLIP 编码、pgvector 检索、图片上传
├── modules.py             # PostgreSQL 数据访问、认证（Flask-Login）、缩略图生成
├── templates/             # Jinja2 模板（base → 页面，部分组件在 modules/）
├── static/                # Tailwind CSS 输出、JS（global.js）、字体、SVG 图标
├── tools/                 # 图片标签导入、向量生成、命令行检索
├── test/                  # Locust 压测 + 论文基准脚本
├── datas/                 # 本地图片库（已忽略，不提交）
├── images.sql             # PostgreSQL 建表脚本（含 pgvector 扩展与向量列）
└── config.ini             # 数据库连接、搜索参数、相册过滤
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Add/change a route | `app.py` | Flask 装饰器，全局 `text_model`、`image_model` |
| Add DB query | `modules.py` | psycopg、`get_db_connection()`、`MImage`、`DB_CONFIG` |
| Modify search | `app.py:search_by_text()` / `app.py:search_image_by_image()` / `modules.py:search_similar_images()` | CLIP 编码后用 pgvector 余弦检索 |
| Change UI template | `templates/*.html` | Jinja2 blocks, single-page JS-driven UX |
| Add frontend JS | `static/js/global.js` | Toast/prompt system, multi-select, tag/gallery CRUD |
| Change CSS | `static/src/input.css` → Tailwind build | `npm run create-css` recompiles |
| Image upload flow | `app.py:upload_images()` + `insert_imgs()` | 图片文件、image 行、相册关系和 embedding 一次事务写入 |
| Gallery management | `app.py` routes + `modules.py` | Protected galleries (`所有图片`, `未归类`, `上传图片`) |
| Tag management | `app.py:add_tag()` / `remove_tag()` → `modules.py` | Orphan tag cleanup on delete |
| Config | `config.ini` | `DB_CONFIG`, `top_k`, `top_p`, `per_page`, `ignored_galleries` |

## CODE MAP

| Symbol | Type | File | Role |
|--------|------|------|------|
| `app.py` | Flask app | `./app.py` | 全部 HTTP 路由、模型全局变量、向量写入 |
| `modules.py` | Module | `./modules.py` | 数据库查询、`User`/`MImage`、`LoginForm`、缩略图、向量检索 |
| `global.js` | JS | `./static/js/global.js` | Toast、prompt、标签/相册/喜欢、批量选择 |
| `search_by_text()` | Function | `app.py` | M-CLIP 编码 + pgvector 自然语言检索 |
| `search_image_by_image()` | Function | `app.py` | OpenCLIP 编码 + pgvector 相似图片检索 |
| `insert_imgs()` | Function | `app.py` | 保存文件并写入 image、gallery_image、embedding |
| `search_similar_images()` | Function | `modules.py` | pgvector 余弦距离查询，返回图片 ID 与相似度 |
| `search_images_by_tags()` | Function | `modules.py` | SQL 标签搜索（精确 / 模糊） |
| `get_cache_image_path()` | Function | `modules.py` | 缩略图生成（WebP，两级哈希目录） |
| `picture_tags_setter.py` | Script | `tools/img_setter/` | 导入图片/标签/相册元数据，可选生成 CLIP 向量 |

## CONVENTIONS

- **Chinese comments** throughout Python/JS codebase
- **`print()` logging** — no logging framework; Chinese `[操作]` prefix for user actions
- **Session-based state**: `DarkMode`, `EXACTMATCH`, `NLP_MATCH`, `PHONEUA` stored in Flask session
- **Global modules import**: `from modules import *` in `app.py` (flat namespace)
- **Protected galleries** ("所有图片", "未归类", "上传图片") enforced in `modules.py`
- **单表向量存储**: `image.embedding vector(640)`，由 pgvector 的 HNSW 索引（`vector_cosine_ops`）检索，不再维护独立索引文件
- **Config**: single `config.ini` read at module load; `DB_CONFIG` 是 psycopg 连接参数字典
- **Models**: M-CLIP 从本地 Hugging Face 缓存加载；OpenCLIP 直接使用 `~/.cache/huggingface/hub/vit_b_16_plus_240-laion400m_e32-699c4b84.pt`

## ANTI-PATTERNS

- `from modules import *` — pollutes `app.py` namespace
- Global mutable state (`ALL_GALLERIES`, `latest_results`) — not thread-safe
- Direct psycopg connections per-request (no connection pool)
- No type annotations on route handlers
- `calculate_image_hash()` uses MD5 on filepath string, not file content
- `app.secret_key = "supersecret"` — hardcoded secret

## COMMANDS

```bash
# 启动开发服务器（端口 12000，threaded）
python app.py

# 重建 Tailwind CSS
npm run create-css

# 安装 Python 依赖
pip install -r requirements.txt

# 数据库初始化（需要本机 PostgreSQL 18 + pgvector）
psql -d postgres -c "CREATE ROLE picsearcher LOGIN PASSWORD 'password';"
psql -d postgres -c "CREATE DATABASE picsearcher OWNER picsearcher;"
psql -d picsearcher -c "CREATE EXTENSION vector;"
psql -U picsearcher -d picsearcher -f images.sql

# 导入图片、标签与相册元数据（默认不生成向量）
python tools/img_setter/picture_tags_setter.py datas/pixabay_images

# 生成 CLIP 向量写入 image.embedding
python tools/img_setter/picture_tags_setter.py datas/pixabay_images --with-embeddings

# 创建登录用户
python tools/create_user.py --username admin

# 命令行检索
python tools/nlp_search.py --text "a cat on the grass"

# Locust 压测（需要先安装 locust）
locust -f test/locust_test.py

# 论文基准（conda 环境 web）
python test/benchmark.py
```

## NOTES

- Server listens on `http://localhost:12000` (hardcoded in `app.py`)
- 启动时检查数据库连接和 pgvector 扩展，扩展缺失会直接退出
- M-CLIP + OpenCLIP models loaded at startup (HF mirror `hf-mirror.com`)
- Dark mode defaults to `True` on first visit
- Uploaded images saved to `./upload/` as JPEG
