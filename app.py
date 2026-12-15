import glob
from pydoc import text
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_file,
    session,
    abort,
    make_response,
)
from flask_bcrypt import Bcrypt
from flask_login import (
    LoginManager,
    login_user,
    login_required,
    logout_user,
    current_user,
)
import os
from tqdm import trange
from modules import *
from werkzeug.serving import WSGIRequestHandler
from werkzeug.utils import secure_filename
import torch
import open_clip
import numpy as np
from PIL import Image

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
app = Flask(__name__)
from multilingual_clip import pt_multilingual_clip
import transformers
import traceback

text_model = pt_multilingual_clip.MultilingualCLIP.from_pretrained(
    "M-CLIP/XLM-Roberta-Large-Vit-B-16Plus", local_files_only=True
)
tokenizer = transformers.AutoTokenizer.from_pretrained(
    "M-CLIP/XLM-Roberta-Large-Vit-B-16Plus", local_files_only=True
)
if not os.path.exists(OPENCLIP_WEIGHTS):
    raise FileNotFoundError(f"缺少 OpenCLIP 权重文件: {OPENCLIP_WEIGHTS}")
image_model, _, preprocess = open_clip.create_model_and_transforms(
    "ViT-B-16-plus-240", pretrained=OPENCLIP_WEIGHTS
)
print(text_model is None)
print("PostgreSQL 向量检索已就绪")
print("ready to perform nlp search")


app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600
app.secret_key = "supersecret"
bcrypt = Bcrypt(app)  # 用于加密密码
login_manager = LoginManager(app)
login_manager.login_view = "login"
HOSTS = ["192.168.137.1", "127.0.0.1", "118.202.40.143"]
ALL_GALLERIES = get_all_galleries()


def search_by_text(text, top_k=20, top_p=0.18):
    # 使用 tokenizer 生成 tokenized 输入，并转移到相同的设备
    global text_model, tokenizer
    if text_model is None or tokenizer is None:
        print("重新加载 M-CLIP 模型和 tokenizer")
        text_model = pt_multilingual_clip.MultilingualCLIP.from_pretrained(
            "M-CLIP/XLM-Roberta-Large-Vit-B-16Plus", local_files_only=True
        )
        tokenizer = transformers.AutoTokenizer.from_pretrained(
            "M-CLIP/XLM-Roberta-Large-Vit-B-16Plus", local_files_only=True
        )
    with torch.no_grad():
        res = text_model.forward(text, tokenizer)
    # 将向量转换为 numpy 数组，并提取第一维的向量
    vector = res.cpu().numpy()[0]

    # 在 pgvector 中按余弦相似度搜索最相似的图片
    ids, scores = search_similar_images(vector, top_k)
    filtered = [(image_id, score) for image_id, score in zip(ids, scores) if score >= top_p]
    filtered_I = [image_id for image_id, _ in filtered]
    filtered_D = [score for _, score in filtered]

    return filtered_I, filtered_D


def deal_transparent(image):
    if image.mode == "P" and "transparency" in image.info:
        # 转换为RGBA并创建白色背景
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255))
        image = Image.alpha_composite(background, image).convert("RGB")
    return image


def insert_imgs(imgs: list, pic_names: list):
    """
    插入图片到 PostgreSQL，图片文件保存到 upload 目录，嵌入写入 image.embedding。

    1.imgs 是 PIL Image 对象列表，
    2.pic_names 是图片名称列表。
    """
    # 1. 准备 CLIP 模型和预处理
    device = "cuda" if torch.cuda.is_available() else "cpu"
    global image_model, preprocess
    image_model = image_model.to(device)

    # 校验入参
    if len(imgs) != len(pic_names):
        raise ValueError("Length of imgs and pic_names must be the same.")
    if not imgs:
        print("No images to insert.")
        return

    # 2. 保存文件并跳过数据库中已存在的路径
    img_waiting = []
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            for img, name in zip(imgs, pic_names):
                pic = name.strip()
                path = os.path.join("./upload", f"{pic}.jpg")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                img.save(path, format="JPEG")

                cursor.execute("SELECT 1 FROM image WHERE filepath=%s", (path,))
                if cursor.fetchone():
                    continue
                img_waiting.append((path, calculate_image_hash(path), deal_transparent(img)))

    if not img_waiting:
        print("No new images to insert.")
        return

    # 3. 批量提取图片嵌入并归一化
    tensors = [preprocess(im).unsqueeze(0).to(device) for _, _, im in img_waiting]
    with torch.no_grad():
        embs = [image_model.encode_image(t).cpu().numpy()[0] for t in tensors]
    embs = normalize_embeddings(np.stack(embs))

    # 4. 图片记录、相册关系和嵌入在同一个事务中写入
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            # 确保"上传图片"相册存在（兼容旧名称"upload"）
            cursor.execute("SELECT id FROM gallery WHERE name=%s", ("上传图片",))
            row = cursor.fetchone()
            if row is None:
                cursor.execute("SELECT id FROM gallery WHERE name=%s", ("upload",))
                row = cursor.fetchone()
                if row:
                    cursor.execute(
                        "UPDATE gallery SET name=%s WHERE id=%s",
                        ("上传图片", row[0]),
                    )
            if row is None:
                cursor.execute(
                    "INSERT INTO gallery(name) VALUES(%s) RETURNING id",
                    ("上传图片",),
                )
                gallery_id = cursor.fetchone()[0]
            else:
                gallery_id = row[0]

            for (path, filehash, _), emb in zip(img_waiting, embs):
                cursor.execute(
                    "INSERT INTO image(filepath, hash, embedding) "
                    "VALUES(%s,%s,%s) RETURNING id",
                    (path, filehash, emb),
                )
                image_id = cursor.fetchone()[0]
                cursor.execute(
                    "INSERT INTO gallery_image(image_id,gallery_id) VALUES(%s,%s)",
                    (image_id, gallery_id),
                )

    print(f"Inserted {len(img_waiting)} images into PostgreSQL.")
    global ALL_GALLERIES
    ALL_GALLERIES = get_all_galleries()


@app.route("/upload_images", methods=["POST"])
@login_required
def upload_images():
    # 1. 从请求中获取文件列表
    uploaded_files = request.files.getlist("images")

    if not uploaded_files:
        print(f"[操作] 用户 {current_user.username} 上传图片 - 失败: 没有选择任何文件")
        return jsonify({"status": "error", "message": "没有选择任何文件。"}), 400

    pil_images = []
    pic_names = []

    # 2. 将上传的文件转换为 PIL Image 对象和安全的文件名
    for file in uploaded_files:
        if file and file.filename:
            try:
                # 使用 Pillow 打开图片
                img = Image.open(file.stream).convert("RGB")
                pil_images.append(img)

                # 使用 werkzeug 提供的函数来获取安全的文件名，并去除扩展名
                # 例如: 'My Cool Picture.jpg' -> 'My_Cool_Picture'
                base_filename = os.path.splitext(secure_filename(file.filename))[0]
                pic_names.append(base_filename)

            except Exception as e:
                print(f"无法处理文件 {file.filename}: {e}")
                # 如果一个文件有问题，可以跳过它或返回错误
                continue

    if not pil_images:
        print(
            f"[操作] 用户 {current_user.username} 上传图片 - 失败: 所有文件都无法处理"
        )
        return jsonify({"status": "error", "message": "所有文件都无法处理。"}), 400

    try:
        # 3. 调用您提供的核心函数
        insert_imgs(imgs=pil_images, pic_names=pic_names)

        message = f"成功处理并上传了 {len(pil_images)} 张图片。"
        print(
            f"[操作] 用户 {current_user.username} 上传了 {len(pil_images)} 张图片 - 成功"
        )
        return jsonify({"status": "success", "message": message}), 200

    except Exception as e:
        # insert_imgs 内部有自己的异常处理和回滚逻辑，但我们在这里捕获以防万一
        print(f"调用 insert_imgs 时发生未知错误: {e}")
        return jsonify({"status": "error", "message": f"服务器内部错误: {e}"}), 500


def search_image_by_image(img: Image):
    """
    根据输入的图片，使用 OpenCLIP 模型提取嵌入，并在 pgvector 中搜索最相似的图片。
    :param img: 输入的 PIL Image 对象
    :return: 返回最相似图片的索引和分数
    """
    device = "cuda" if torch.cuda.is_available() else "cpu"
    global image_model, preprocess
    image_model.to(device)

    # 处理调色板图片的透明度
    if img.mode == "P" and "transparency" in img.info:
        # 转换为RGBA并创建白色背景
        img = img.convert("RGBA")
        background = Image.new("RGBA", img.size, (255, 255, 255))
        img = Image.alpha_composite(background, img).convert("RGB")
    else:
        # 否则直接转换为RGB
        img = img.convert("RGB")

    # 预处理图片并提取嵌入
    inputs = preprocess(img).unsqueeze(0).to(device)
    with torch.no_grad():
        image_features = image_model.encode_image(inputs)
    vector = image_features.cpu().numpy()[0]

    # 在 pgvector 中搜索最相似的图片
    ids, scores = search_similar_images(vector, 20)

    return ids, scores


# 将原来的 /search_img 路由替换为以下版本
@app.route("/search_img", methods=["GET", "POST"])  # 1. 同时允许 GET 和 POST
@login_required
def search_img():
    global latest_results, latest_search_tags

    # 2. 处理初始的图片上传
    if request.method == "POST":
        uploaded_file = request.files.get("image")
        if not uploaded_file or uploaded_file.filename == "":
            return redirect(url_for("index"))

        try:
            img = Image.open(uploaded_file.stream).convert("RGB")
            idxs, scores = search_image_by_image(img)
            latest_results = [get_image_hash_by_id(int(i)) for i in idxs]
            latest_results = [i for i in latest_results if i is not None]
            latest_search_tags = "[相似图片搜索结果]"
            session["NLP_MATCH"] = False
            session["EXACTMATCH"] = False
            # 3. 关键改动：重定向到GET路由，这为分页创建了一个干净的URL
            return redirect(url_for("search_img"))
        except Exception as e:
            print(f"Error during image search: {e}")
            return redirect(url_for("index"))

    # 4. 处理分页请求 (GET)
    # 这段代码现在会处理初始重定向和所有后续的分页点击
    page = request.args.get("page", 1, type=int)
    per_page = IMG_PER_PG

    total_images = len(latest_results)
    if total_images == 0:
        return render_template(
            "results.html",
            images=None,
            Username=current_user.username,
            init_tags=latest_search_tags,
            darkmode=session.get("DarkMode", True),
            search_endpoint="search_img",  # 传递端点名称
        )

    total_pages = (total_images + per_page - 1) // per_page
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    images_paginated = latest_results[start_idx:end_idx]

    images = [
        MImage(
            image_id,
            get_image_tags(image_id),
            get_image_id_by_hash(image_id),
            is_user_like(get_image_id_by_hash(image_id), current_user.id),
        )
        for image_id in images_paginated
    ]

    start_page = max(page - 1, 1)
    end_page = min(page + 1, total_pages)

    return render_template(
        "results.html",
        images=images,
        Username=current_user.username,
        init_tags=latest_search_tags,
        exactmatch=False,
        nlpsearch=False,
        phoneua=session.get("PHONEUA", False),
        current_page=page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
        total_count=total_images,
        darkmode=session.get("DarkMode", True),
        search_endpoint="search_img",  # 5. 告诉模板当前是图片搜索的分页
    )


@app.after_request
def add_cache_headers(response):
    if "static/" in request.path:
        response.cache_control.max_age = 3600
    return response


@login_manager.user_loader
def load_user(user_id):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT uid, username, password_hash FROM users WHERE uid = %s",
                (user_id,),
            )
            user = cursor.fetchone()
    if user:
        return User(id=user[0], username=user[1], password_hash=user[2])
    return None


# 首页路由
@app.route("/")
def index():
    if session.get("DarkMode") is None:
        session["DarkMode"] = True
    if current_user.is_authenticated:
        return render_template(
            "search.html",
            Username=current_user.username,
            exactmatch=session.get("EXACTMATCH", False),
            nlpsearch=session.get("NLP_MATCH", False),
            darkmode=session.get("DarkMode", True),
        )
    return redirect(
        url_for("login", loginreq=True, darkmode=session.get("DarkMode", True))
    )


latest_results = []
latest_search_tags = ""


# 搜索图片路由
@app.route("/search/", methods=["POST", "GET"])
@login_required
def search():
    global latest_results, latest_search_tags
    session["PHONEUA"] = is_phone(request)

    # 获取当前页码，默认为第1页
    page = request.args.get("page", 1, type=int)
    per_page = IMG_PER_PG  # 每页显示的图片数量，可根据需要调整
    tags = request.args.get("tags", "").strip()
    prev_exact = session.get("EXACTMATCH", False)
    prev_nlp = session.get("NLP_MATCH", False)
    exact_match = "exact_match" in request.args
    nlp_match = "nlp_match" in request.args
    # print(exact_match, nlp_match)
    # nlp_match = "nlp_match" in request.form  # 更简单的检查方式
    # exact_match = "exact_match" in request.form
    session.update({"NLP_MATCH": nlp_match, "EXACTMATCH": exact_match})

    # tags = request.form.get("tags", "").strip()

    if not tags:
        return redirect(url_for("index"))
    if not tags == latest_search_tags or (
        prev_exact != exact_match or prev_nlp != nlp_match
    ):
        if nlp_match:
            print(f"使用自然语言搜索 {tags}")
            try:
                idxs, scores = search_by_text(tags, TOP_K, TOP_P)
                latest_results = [get_image_hash_by_id(int(i)) for i in idxs]
                # remove None
                latest_results = [i for i in latest_results if i is not None]
                print(
                    f"res: {[(int(idxs[i]),float(scores[i])) for i in range(len(idxs))]}"
                )
            except Exception as e:
                print("自然语言搜索失败，已切换回标签搜索", e)
                print("".join(traceback.format_tb(e.__traceback__)))
                session["NLP_MATCH"] = False
                latest_results = search_images_by_tags(tags.split(","), exact_match)
        else:
            latest_results = search_images_by_tags(tags.split(","), exact_match)

        latest_search_tags = tags

    # 分页逻辑
    total_images = len(latest_results)
    total_pages = (total_images + per_page - 1) // per_page  # 计算总页数
    # page = min(page, total_pages)
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    images_paginated = latest_results[start_idx:end_idx]  # 获取当前页的图片

    images = [
        MImage(
            image_id,
            get_image_tags(image_id),
            get_image_id_by_hash(image_id),
            is_user_like(get_image_id_by_hash(image_id), current_user.id),
        )
        for image_id in images_paginated
    ]
    if not images:
        return render_template(
            "results.html",
            images=None,  # 传递空的images列表
            Username=current_user.username,
            init_tags=latest_search_tags,
            exactmatch=session.get("EXACTMATCH", False),
            nlpsearch=session.get("NLP_MATCH", False),
            darkmode=session.get("DarkMode", True),
        )

    start_page = max(page - 1, 1)
    end_page = min(page + 1, total_pages)
    # 确保页码不超过总页数
    return render_template(
        "results.html",
        images=images,  # 传递当前页的图片列表
        Username=current_user.username,
        init_tags=latest_search_tags,
        exactmatch=session.get("EXACTMATCH", False),
        phoneua=session.get("PHONEUA", False),
        current_page=page,  # 当前页码
        total_pages=total_pages,  # 总页数
        start_page=start_page,  # 分页的起始页
        end_page=end_page,  # 分页的结束页
        total_count=total_images,  # 总图片数量
        darkmode=session.get("DarkMode", True),
        nlpsearch=session.get("NLP_MATCH", False),
        search_endpoint="search",
    )


# 图片缩放并展示路由
@app.route("/images/<image_hash>/")
@login_required
def get_image(image_hash):
    thumb_path = get_cache_image_path(image_hash)
    if not thumb_path:
        abort(404)  # 不存在图片
    response = make_response(send_file(thumb_path, mimetype="image/webp"))
    response.cache_control.max_age = 86400 * 30  # 缓存30天
    return response


@app.route("/get_image_tags/<image_hash>/")
def get_image_tags_route(image_hash):
    tags = get_image_tags(image_hash)
    return jsonify({"tags": tags})


# 原图下载路由
@app.route("/original/<image_hash>/", methods=["GET"])
@login_required
def get_original_image(image_hash):
    # 从数据库中根据image_id获取原图路径
    file_path = get_image_path_by_hash(image_hash)
    if not file_path:
        abort(404)
    print("getting original image")
    return send_file(file_path)


@app.route("/gallery/")
@login_required
def gallery():
    page = request.args.get("page", 1, type=int)
    sort_by = request.args.get("sort", "name")
    if sort_by not in ("name", "created"):
        sort_by = "name"
    order = request.args.get("order", "desc" if sort_by == "created" else "asc")
    if order not in ("asc", "desc"):
        order = "asc"
    per_page = 12
    all_galleries = get_all_galleries(sort_by, order)
    total = len(all_galleries)
    offset = (page - 1) * per_page
    galleries = all_galleries[offset : offset + per_page]
    total_pages = (total + per_page - 1) // per_page  # 计算总页数
    if page > total_pages:
        # 如果请求的页码超过总页数，重定向到最后一页
        return redirect(url_for("gallery", page=total_pages, sort=sort_by, order=order))
    start_page = max(page - 2, 1)
    end_page = min(page + 2, total_pages)
    return render_template(
        "gallery.html",
        Username=current_user.username,
        init_tags="",
        ingallery=False,
        galleries=galleries,
        phoneua=is_phone(request),
        total_pages=total_pages,
        current_page=page,
        start_page=start_page,
        end_page=end_page,
        nlpsearch=session.get("NLP_MATCH", False),
        exactmatch=session.get("EXACTMATCH", False),
        darkmode=session.get("DarkMode", True),
        sort_by=sort_by,
        order=order,
    )


@app.route("/gallery-<gallery_name>/")
@login_required
def into_gallery(gallery_name):
    is_special = is_gallery_protected(gallery_name)
    if not is_special and not isGalleyExist(gallery_name):
        abort(404)

    current_page = request.args.get("page", 1, type=int)
    images_per_page = IMG_PER_PG

    if gallery_name == "所有图片":
        total_images = get_all_images_count()
        images = get_all_images(current_page, current_user.id, images_per_page)
    elif gallery_name == "未归类":
        total_images = get_uncategorized_images_count()
        images = get_uncategorized_images(
            current_page, current_user.id, images_per_page
        )
    else:
        total_images = get_gallery_images_count(gallery_name)
        images = get_gallery_images(
            gallery_name, current_page, current_user.id, images_per_page
        )

    print(f"gallery_name: {gallery_name}, total_images: {total_images}")

    if total_images == 0:
        total_pages = 1
    else:
        total_pages = (total_images + images_per_page - 1) // images_per_page
        if current_page > total_pages:
            return redirect(
                url_for("into_gallery", gallery_name=gallery_name, page=total_pages)
            )
        if total_images % images_per_page == 0:
            total_pages = max(total_pages - 1, 1)
    print(total_pages)

    start_page = max(current_page - 1, 1)
    end_page = min(current_page + 1, total_pages)

    return render_template(
        "gallery.html",
        Username=current_user.username,
        gallery_name=gallery_name,
        ingallery=True,
        is_special=is_special,
        init_tags="",
        images=images,
        current_page=current_page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
        phoneua=is_phone(request),
        total_count=total_images,
        nlpsearch=session.get("NLP_MATCH", False),
        exactmatch=session.get("EXACTMATCH", False),
        darkmode=session.get("DarkMode", True),
    )


@app.route("/galleries/<gallery_name>/")
@login_required
def get_galleries(page, per_page) -> list[str]:
    offset = (page - 1) * per_page
    # Use ALL_GALLERIES to get the gallery names
    return ALL_GALLERIES[offset : offset + per_page]


@app.route("/gallery_cover/<gallery_name>/")
@login_required
def get_gallery_cover(gallery_name):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            # Prefer the explicitly set cover image
            cursor.execute(
                "SELECT i.hash FROM image i JOIN gallery g ON i.id = g.cover_image_id "
                "WHERE g.name = %s",
                (gallery_name,),
            )
            row = cursor.fetchone()
            if not row:
                # Fall back to first image in gallery
                cursor.execute(
                    "SELECT i.hash FROM image i JOIN gallery_image gi ON i.id = gi.image_id "
                    "JOIN gallery g ON gi.gallery_id = g.id WHERE g.name = %s LIMIT 1",
                    (gallery_name,),
                )
                row = cursor.fetchone()
    if not row:
        return send_file("static/imgs/sample1.jpg")
    filehash = row[0]
    filepath = get_cache_image_path(filehash, 1000, 1000)
    if not filepath or not os.path.exists(filepath):
        return send_file("static/imgs/sample1.jpg")

    response = make_response(send_file(filepath, mimetype="image/webp"))
    response.cache_control.no_cache = True
    return response


@app.route("/get_galleries")
@login_required
def get_galleries_json():
    names = get_all_gallery_names()
    return jsonify({"galleries": names})


@app.route("/api/galleries")
@login_required
def api_galleries():
    page = request.args.get("page", 1, type=int)
    sort_by = request.args.get("sort", "name")
    if sort_by not in ("name", "created"):
        sort_by = "name"
    order = request.args.get("order", "desc" if sort_by == "created" else "asc")
    if order not in ("asc", "desc"):
        order = "asc"
    per_page = 12
    all_galleries = get_all_galleries(sort_by, order)
    total = len(all_galleries)
    total_pages = max((total + per_page - 1) // per_page, 1)
    offset = (page - 1) * per_page
    galleries = all_galleries[offset : offset + per_page]
    return jsonify(
        {
            "galleries": galleries,
            "total_pages": total_pages,
            "current_page": page,
            "sort_by": sort_by,
            "order": order,
        }
    )


@app.route("/rename_gallery", methods=["POST"])
@login_required
def rename_gallery_route():
    data = request.get_json()
    old_name = data.get("old_name", "").strip()
    new_name = data.get("new_name", "").strip()
    if not old_name or not new_name:
        print(f"[操作] 用户 {current_user.username} 重命名相册 - 失败: 名称不能为空")
        return jsonify({"success": False, "message": "名称不能为空"})
    if is_gallery_protected(old_name):
        print(
            f"[操作] 用户 {current_user.username} 重命名相册 '{old_name}' - 失败: 受保护的相册不可修改"
        )
        return jsonify({"success": False, "message": "受保护的相册不可修改"})
    if rename_gallery(old_name, new_name):
        global ALL_GALLERIES
        ALL_GALLERIES = get_all_galleries()
        print(
            f"[操作] 用户 {current_user.username} 将相册 '{old_name}' 重命名为 '{new_name}' - 成功"
        )
        return jsonify({"success": True, "message": "相册已重命名"})
    print(
        f"[操作] 用户 {current_user.username} 重命名相册 '{old_name}' - 失败: 名称可能已存在"
    )
    return jsonify({"success": False, "message": "重命名失败，名称可能已存在"})


@app.route("/delete_gallery", methods=["POST"])
@login_required
def delete_gallery_route():
    data = request.get_json()
    gallery_name = data.get("gallery_name", "").strip()
    if not gallery_name:
        print(f"[操作] 用户 {current_user.username} 删除相册 - 失败: 相册名不能为空")
        return jsonify({"success": False, "message": "相册名不能为空"})
    if is_gallery_protected(gallery_name):
        print(
            f"[操作] 用户 {current_user.username} 删除相册 '{gallery_name}' - 失败: 受保护的相册不可删除"
        )
        return jsonify({"success": False, "message": "受保护的相册不可删除"})
    if delete_gallery_by_name(gallery_name):
        global ALL_GALLERIES
        ALL_GALLERIES = get_all_galleries()
        print(f"[操作] 用户 {current_user.username} 删除相册 '{gallery_name}' - 成功")
        return jsonify({"success": True, "message": "相册已删除"})
    print(
        f"[操作] 用户 {current_user.username} 删除相册 '{gallery_name}' - 失败: 相册不存在"
    )
    return jsonify({"success": False, "message": "相册不存在"})


@app.route("/add_image_to_gallery", methods=["POST"])
@login_required
def add_image_to_gallery_route():
    data = request.get_json()
    image_id = data.get("image_id")
    gallery_name = data.get("gallery_name", "").strip()
    if not image_id or not gallery_name:
        print(f"[操作] 用户 {current_user.username} 添加到相册 - 失败: 参数不完整")
        return jsonify({"success": False, "message": "参数不完整"})
    if is_gallery_protected(gallery_name):
        print(
            f"[操作] 用户 {current_user.username} 添加到相册 '{gallery_name}' - 失败: 受保护的相册"
        )
        return jsonify({"success": False, "message": "不能添加到受保护的相册"})
    result = add_image_to_gallery(image_id, gallery_name)
    if result == "duplicate":
        print(
            f"[操作] 用户 {current_user.username} 将图片 {image_id} 添加到相册 '{gallery_name}' - 失败: 已在该相册中"
        )
        return jsonify(
            {"success": False, "duplicate": True, "message": "图片已在该相册中"}
        )
    if result:
        global ALL_GALLERIES
        ALL_GALLERIES = get_all_galleries()
        print(
            f"[操作] 用户 {current_user.username} 将图片 {image_id} 添加到相册 '{gallery_name}' - 成功"
        )
        return jsonify({"success": True, "message": "已添加到相册"})
    print(
        f"[操作] 用户 {current_user.username} 将图片 {image_id} 添加到相册 '{gallery_name}' - 失败"
    )
    return jsonify({"success": False, "message": "添加失败"})


@app.route("/remove_image_from_gallery", methods=["POST"])
@login_required
def remove_image_from_gallery_route():
    data = request.get_json()
    image_id = data.get("image_id")
    gallery_name = data.get("gallery_name", "").strip()
    if not image_id or not gallery_name:
        print(f"[操作] 用户 {current_user.username} 从相册移除图片 - 失败: 参数不完整")
        return jsonify({"success": False, "message": "参数不完整"})
    if remove_image_from_gallery(image_id, gallery_name):
        print(
            f"[操作] 用户 {current_user.username} 从相册 '{gallery_name}' 移除图片 {image_id} - 成功"
        )
        return jsonify({"success": True, "message": "已从相册中移除"})
    print(
        f"[操作] 用户 {current_user.username} 从相册 '{gallery_name}' 移除图片 {image_id} - 失败"
    )
    return jsonify({"success": False, "message": "移除失败"})


@app.route("/set_gallery_cover", methods=["POST"])
@login_required
def set_gallery_cover_route():
    data = request.get_json()
    image_id = data.get("image_id")
    gallery_name = data.get("gallery_name", "").strip()
    if not image_id or not gallery_name:
        print(f"[操作] 用户 {current_user.username} 设置封面 - 失败: 参数不完整")
        return jsonify({"success": False, "message": "参数不完整"})
    if set_gallery_cover(image_id, gallery_name):
        print(
            f"[操作] 用户 {current_user.username} 设置相册 '{gallery_name}' 封面为图片 {image_id} - 成功"
        )
        return jsonify({"success": True, "message": "封面已更新"})
    print(f"[操作] 用户 {current_user.username} 设置相册 '{gallery_name}' 封面 - 失败")
    return jsonify({"success": False, "message": "设置封面失败"})


@app.route("/create_gallery", methods=["POST"])
@login_required
def create_gallery_route():
    data = request.get_json()
    name = data.get("name", "").strip()
    if not name:
        print(f"[操作] 用户 {current_user.username} 创建相册 - 失败: 名称不能为空")
        return jsonify({"success": False, "message": "相册名不能为空"})
    if is_gallery_protected(name):
        print(
            f"[操作] 用户 {current_user.username} 创建相册 '{name}' - 失败: 受保护的名称"
        )
        return jsonify({"success": False, "message": "不能使用此名称"})
    gid, is_new = create_gallery_if_not_exists(name)
    if gid and is_new:
        global ALL_GALLERIES
        ALL_GALLERIES = get_all_galleries()
        print(f"[操作] 用户 {current_user.username} 创建相册 '{name}' - 成功")
        return jsonify({"success": True, "message": "相册已创建", "gallery_id": gid})
    if gid and not is_new:
        print(
            f"[操作] 用户 {current_user.username} 创建相册 '{name}' - 失败: 名称已存在"
        )
        return jsonify({"success": False, "message": "相册名字已存在"})
    print(f"[操作] 用户 {current_user.username} 创建相册 '{name}' - 失败")
    return jsonify({"success": False, "message": "创建失败"})


# 登录页面路由
@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    session["PHONEUA"] = is_phone(request)
    focuspassword = False
    if request.args.get("loginreq") == "True":
        flash("请先登录", "danger")
        print("请先登录")
    if form.validate_on_submit():
        with get_db_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT uid, username, password_hash FROM users WHERE username = %s",
                    (form.username.data,),
                )
                user = cursor.fetchone()

        if user and bcrypt.check_password_hash(user[2], form.password.data):
            user_obj = User(id=user[0], username=user[1], password_hash=user[2])
            uname = user[1]
            login_user(user_obj)
            # flash("Login successful!", "success")
            print(f"用户 {uname} 登录成功")
            return redirect(url_for("index"))

        flash("用户名或密码错误", "danger")
        focuspassword = True
    else:
        form.username.data = ""

    return render_template(
        "login.html",
        form=form,
        focuspassword=focuspassword,
        darkmode=session.get("DarkMode", True),
    )


# 管理页面路由 (添加用户)
@app.route("/admin", methods=["GET"])
@login_required
def admin():
    return render_template(
        "admin.html",
        Username=current_user.username,
        users=fetch_users(),
        darkmode=session.get("DarkMode", True),
        nlpsearch=session.get("NLP_MATCH", False),
        exactmatch=session.get("EXACTMATCH", False),
        images=fetch_user_liked(current_user.id),
    )


@app.route("/register", methods=["POST"])
@login_required
def add_user():
    data = request.get_json()
    username = data.get("username")
    password = data.get("password")
    print(f"用户请求注册, 用户名: {username}, 密码: {password}")
    if not username or not password:
        print(
            f"[操作] 管理员 {current_user.username} 添加用户 - 失败: 用户名或密码为空"
        )
        return jsonify({"success": False, "message": "用户名或密码不能为空"})
    else:
        if add_user_to_db(username, password):
            print(f"[操作] 管理员 {current_user.username} 添加用户 '{username}' - 成功")
            return jsonify(
                {
                    "success": True,
                    "message": f"已添加用户{username}",
                    "user": fetch_user(username),
                }
            )
        else:
            print(
                f"[操作] 管理员 {current_user.username} 添加用户 '{username}' - 失败: 用户名已存在"
            )
            flash(f"用户名 {username} 已存在", "danger")
            return jsonify({"success": False, "message": "用户名已存在"})


@app.route("/delete_user", methods=["POST"])
@login_required
def delete_user_route():
    if request.is_json:
        data = request.get_json()
        user_id = data.get("user_id")
        if not user_id:
            print(f"[操作] 管理员 {current_user.username} 删除用户 - 失败: 用户ID为空")
            return jsonify({"success": False, "message": "用户ID不能为空"})
        if remove_user_from_db(user_id):
            print(f"[操作] 管理员 {current_user.username} 删除用户 ID={user_id} - 成功")
            return jsonify({"success": True, "message": "用户已删除"})
        else:
            print(
                f"[操作] 管理员 {current_user.username} 删除用户 ID={user_id} - 失败: 用户不存在"
            )
            return jsonify({"success": False, "message": "用户不存在"})
    else:
        flash("非法请求", "danger")
        return redirect(url_for("admin"))


@app.route("/delete_image", methods=["POST"])
@login_required
def delete_image_route():
    if request.is_json:
        data = request.get_json()
        image_id = data.get("image_id")
        if not image_id:
            print(f"[操作] 用户 {current_user.username} 删除图片 - 失败: 图片ID为空")
            return jsonify({"success": False, "message": "图片ID不能为空"})
        try:
            if del_image_by_id(image_id):
                print(f"[操作] 用户 {current_user.username} 删除图片 {image_id} - 成功")
                return jsonify({"success": True, "message": "图片已删除"})
            else:
                print(
                    f"[操作] 用户 {current_user.username} 删除图片 {image_id} - 失败: 图片不存在"
                )
                return jsonify({"success": False, "message": "图片不存在"})
        except Exception as e:
            print(f"删除图片时发生错误: {e}")
            return jsonify(
                {"success": False, "message": f"删除图片失败，发生未知错误: {e}"}
            )
    else:
        return jsonify({"success": False, "message": "非法请求"}), 400


# 登出路由
@app.route("/logout")
@login_required
def logout():
    logout_user()
    session.pop("_flashes", None)
    return redirect(url_for("login"))


@app.route("/add_tag", methods=["POST"])
def add_tag():
    data = request.get_json()
    image_id = data.get("image_id")
    tag = data.get("tag")
    print(f"[操作] 用户 {current_user.username} 为图片 {image_id} 添加标签 '{tag}'")
    return add_tag_to_image(image_id, tag)


@app.route("/remove_tag", methods=["POST"])
def remove_tag():
    data = request.get_json()
    image_id = data.get("image_id")
    tag = data.get("tag")
    print(f"[操作] 用户 {current_user.username} 从图片 {image_id} 删除标签 '{tag}'")
    return remove_tag_from_image(image_id, tag)


@app.route("/toggle_like", methods=["POST"])
def toggle_like():
    data = request.get_json()
    image_id = data.get("image_id")
    print(f"[操作] 用户 {current_user.username} 切换图片 {image_id} 的喜欢状态")
    return toggle_like_image(image_id, current_user.id)


@app.route("/batch_toggle_like", methods=["POST"])
@login_required
def batch_toggle_like():
    data = request.get_json()
    image_ids = data.get("image_ids", [])
    if not image_ids or not isinstance(image_ids, list):
        return jsonify({"success": False, "message": "参数无效"})
    liked = 0
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            for img_id in image_ids:
                cursor.execute(
                    "INSERT INTO user_liked (image_id, uid) VALUES (%s, %s) "
                    "ON CONFLICT DO NOTHING",
                    (img_id, current_user.id),
                )
                liked += cursor.rowcount
        conn.commit()
        print(
            f"[操作] 用户 {current_user.username} 批量喜欢 {liked}/{len(image_ids)} 张图片 - 成功"
        )
        return jsonify(
            {"success": True, "count": liked, "message": f"已喜欢 {liked} 张图片"}
        )
    except Exception as e:
        conn.rollback()
        print(f"[操作] 用户 {current_user.username} 批量喜欢图片 - 失败: {e}")
        return jsonify({"success": False, "message": f"操作失败: {e}"})
    finally:
        conn.close()


@app.route("/batch_add_to_gallery", methods=["POST"])
@login_required
def batch_add_to_gallery():
    data = request.get_json()
    image_ids = data.get("image_ids", [])
    gallery_name = data.get("gallery_name", "").strip()
    if not image_ids or not isinstance(image_ids, list) or not gallery_name:
        return jsonify({"success": False, "message": "参数无效"})
    if is_gallery_protected(gallery_name):
        return jsonify({"success": False, "message": "不能添加到受保护的相册"})
    gid, _ = create_gallery_if_not_exists(gallery_name)
    if gid is None:
        return jsonify({"success": False, "message": "创建相册失败"})
    added = 0
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            for img_id in image_ids:
                cursor.execute(
                    "INSERT INTO gallery_image (image_id, gallery_id) VALUES (%s, %s) "
                    "ON CONFLICT DO NOTHING",
                    (img_id, gid),
                )
                added += cursor.rowcount
        conn.commit()
        global ALL_GALLERIES
        ALL_GALLERIES = get_all_galleries()
        print(
            f"[操作] 用户 {current_user.username} 批量添加 {added}/{len(image_ids)} 张图片到相册 '{gallery_name}' - 成功"
        )
        return jsonify(
            {
                "success": True,
                "count": added,
                "message": f"已将 {added} 张图片添加到相册",
            }
        )
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "message": f"操作失败: {e}"})
    finally:
        conn.close()


@app.route("/batch_remove_from_gallery", methods=["POST"])
@login_required
def batch_remove_from_gallery():
    data = request.get_json()
    image_ids = data.get("image_ids", [])
    gallery_name = data.get("gallery_name", "").strip()
    if not image_ids or not isinstance(image_ids, list) or not gallery_name:
        return jsonify({"success": False, "message": "参数无效"})
    if is_gallery_protected(gallery_name):
        return jsonify({"success": False, "message": "不能从受保护的相册中移除"})
    removed = 0
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            for img_id in image_ids:
                cursor.execute(
                    "DELETE FROM gallery_image gi USING gallery g "
                    "WHERE gi.gallery_id = g.id AND g.name=%s AND gi.image_id=%s",
                    (gallery_name, img_id),
                )
                removed += cursor.rowcount
        conn.commit()
        print(
            f"[操作] 用户 {current_user.username} 批量从相册 '{gallery_name}' 移除 {removed} 张图片 - 成功"
        )
        return jsonify(
            {
                "success": True,
                "count": removed,
                "message": f"已从相册中移除 {removed} 张图片",
            }
        )
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "message": f"操作失败: {e}"})
    finally:
        conn.close()


@app.route("/batch_delete_image", methods=["POST"])
@login_required
def batch_delete_image():
    data = request.get_json()
    image_ids = data.get("image_ids", [])
    if not image_ids or not isinstance(image_ids, list):
        return jsonify({"success": False, "message": "参数无效"})
    deleted = []
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            for img_id in image_ids:
                cursor.execute("DELETE FROM image WHERE id=%s", (img_id,))
                if cursor.rowcount > 0:
                    deleted.append(int(img_id))
        conn.commit()
        print(
            f"[操作] 用户 {current_user.username} 批量删除 {len(deleted)}/{len(image_ids)} 张图片 - 成功"
        )
        return jsonify(
            {
                "success": True,
                "count": len(deleted),
                "message": f"已删除 {len(deleted)} 张图片",
            }
        )
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "message": f"操作失败: {e}"})
    finally:
        conn.close()


@app.route("/toggle_darkmode", methods=["POST"])
def toggle_darkmode():
    session["DarkMode"] = not session.get("DarkMode", False)
    return jsonify({"darkmode": session["DarkMode"]})


@app.route("/view_all_liked_images", methods=["GET"])
def view_all_liked_images():
    pass


def add_user_to_db(username: str, password: str):
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s) "
                "ON CONFLICT (username) DO NOTHING",
                (
                    username,
                    bcrypt.generate_password_hash(password).decode("utf-8"),
                ),
            )
            return cursor.rowcount > 0


# 404页面
@app.errorhandler(404)
def page_not_found(e):
    return render_template("404.html", darkmode=session.get("DarkMode", True)), 404


if __name__ == "__main__":

    #    test_img_insert(
    #      Image.open("./sample1.jpg")
    # )  # 测试插入一张图片
    # add_user_to_db("admin","passwd")
    # Talisman(app, force_https=True)
    WSGIRequestHandler.protocol_version = "HTTP/1.1"
    app.run(host="localhost", port=12000, debug=True, threaded=True)
