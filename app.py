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
from PIL import Image

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
app = Flask(__name__)
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600
app.secret_key = "supersecret"
bcrypt = Bcrypt(app)  # 用于加密密码
login_manager = LoginManager(app)
login_manager.login_view = "login"
HOSTS = ["192.168.137.1", "127.0.0.1", "118.202.40.143"]
ALL_GALLERIES = get_all_galleries()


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
