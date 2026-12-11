import os

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    jsonify,
    flash,
)
from flask_login import current_user, login_required
from shop_admin import shop_admin_bp, shop_api_bp
from feedback import feedback_bp, feedback_admin_bp
from flask_migrate import Migrate

import cloudinary
import cloudinary.uploader
import cloudinary.api

from extensions import db, login_manager, csrf
from models import User
from auth import auth_bp
from admin_home import admin_home_bp
from announcement import announcement_bp, announcement_admin_bp
from account import account_bp, withdrawn_at
from admin import admin_bp, SHARED_IMAGE_TAG, shared_kind
# 共通基盤（Web版・Android版・iOS版で共通）：アプリから呼ぶ入口 /api/v1/…（api/・common/）
from api import api_v1_bp
# 共通基盤 第2段階：端末内ストレージの持ち主の印（会員ID＋保存領域ID）
from common import storage_owner

app = Flask(__name__, template_folder="templates", static_folder="static")

# 管理画面のログイン状態を保持するために使う。
# 本番では必ず環境変数SECRET_KEYを設定すること（未設定時は毎回ランダムになり、
# サーバー再起動のたびに全員ログアウトされる）。
# Render上（環境変数RENDERがある）でSECRET_KEYが未設定のときは、入れ忘れに気づけるよう、
# わざと起動を止める。手元のパソコンでは、これまでどおり未設定でも動く。
if os.environ.get("RENDER") and not os.environ.get("SECRET_KEY"):
    raise RuntimeError("SECRET_KEY が設定されていません。Renderの環境変数に SECRET_KEY を入れてください。")
app.secret_key = os.environ.get("SECRET_KEY", os.urandom(24))

# ---- ユーザー認証用DB（ログイン対応版：今回はローカル動作確認のみ） ----
# Renderへはまだデプロイしないため、DATABASE_URLが無い場合は
# プロジェクト直下の mirror.db（SQLite）を使う。
_database_url = os.environ.get("DATABASE_URL", "sqlite:///" + os.path.join(app.root_path, "mirror.db"))
if _database_url.startswith("postgres://"):
    _database_url = _database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = _database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db)

csrf.init_app(app)

login_manager.login_view = "auth.login"
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    user = User.query.get(int(user_id))
    # 退会の手続き中の会員は、ログインしていない扱いにする（ほかの端末のログイン状態も使えなくなる）
    if user is not None and withdrawn_at(user.id) is not None:
        return None
    return user


app.register_blueprint(auth_bp)
# 管理者用（新ストレージ V2 に合わせた別系統。一般ユーザーのログインとは別）
app.register_blueprint(admin_bp)
# ショップの商品管理（管理者専用 /admin/shop）と、ショップ画面に公開商品を渡すAPI（/api/shop/items）
app.register_blueprint(shop_admin_bp)
app.register_blueprint(admin_home_bp)
app.register_blueprint(shop_api_bp)
app.register_blueprint(feedback_bp)
app.register_blueprint(feedback_admin_bp)
app.register_blueprint(account_bp)
# アプリ版の入口はクッキーを使わず合言葉（トークン）で確認するため、CSRF対策の対象外にする（api/__init__.py）
csrf.exempt(api_v1_bp)
app.register_blueprint(api_v1_bp)
# 運営管理①（ops/）：異常の記録・警告メール・外部監視の入口 /healthz・運営管理の画面 /admin/ops
import ops  # noqa: E402
ops.init_app(app, csrf)
app.register_blueprint(announcement_bp)
app.register_blueprint(announcement_admin_bp)

# ---- Cloudinary設定 ----
# Render側の環境変数に、以下の3つを設定しておくこと：
#   CLOUDINARY_CLOUD_NAME
#   CLOUDINARY_API_KEY
#   CLOUDINARY_API_SECRET
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True,
)

# ---- 静的ファイル（CSS・JS・画像）の読み込みに、更新時刻の番号を自動で付ける ----
# テンプレートの url_for('static', filename=...) が、/static/x.js?v=1792243862 の形になる。
# ファイルを変えると番号が変わるので、公開したあとも、古いファイルが使われ続けない。
# （テンプレートは書き換えなくてよい。/static/... と直接書いてある所には付かない）
from flask import url_for as _flask_url_for


@app.context_processor
def _versioned_static_url_for():
    def url_for_with_version(endpoint, **values):
        if endpoint == "static" and values.get("filename"):
            try:
                path = os.path.join(app.static_folder, values["filename"])
                values["v"] = int(os.stat(path).st_mtime)
            except (OSError, TypeError):
                pass  # ファイルが見つからなくても、番号なしで普通に動く
        return _flask_url_for(endpoint, **values)

    return dict(url_for=url_for_with_version)



@app.route("/")
def index():
    return render_template("index.html")

@app.route("/smartphone")
def smartphone():
    return render_template("smartphone.html")

@app.route("/mirror")
@login_required
def mirror():
    return render_template("mirror.html")

@app.route("/mobile-mirror")
@login_required
def mobile_mirror():
    return render_template("mobile-mirror.html")


@app.route("/synthesis")
@login_required
def synthesis():
    return render_template("synthesis.html")

@app.route("/simple-synthesis")
@login_required
def simple_synthesis():
    return render_template("simple-synthesis.html")

@app.route("/camera")
@login_required
def camera():
    return render_template("camera.html")

@app.route("/storage-place")
@login_required
def storage_place():
    return render_template("storage-place.html")

# ルナの案内所のスマホ用の画面（/mirror と /mobile-mirror と同じ分け方）。
# 動きは PC用と同じ storage-place.js を使う。
@app.route("/mobile-storage-place")
@login_required
def mobile_storage_place():
    return render_template("mobile-storage-place.html")


# アプリ版への引き継ぎファイルを作る画面。
# 画像はサーバーへ送らず、この端末の中だけで暗号化したファイルを作る（handoff.js）。
@app.route("/handoff")
@login_required
def handoff():
    return render_template("handoff.html")

@app.route("/bg-remove")
@login_required
def bg_removal():
    return render_template("bg-remove.html")

@app.route("/shop")
@login_required
def shop():
    # 無料ショップ「LUMIÈRE by ミラー」（第1段階：画面と商品切り替えのみ）
    return render_template("shop.html")

@app.route("/smartphone-closet")
@login_required
def smartphone_closet():
    # スマホのクローゼット（季節5つ × 5枠。服の画像はストレージのものをIDで呼び出す）
    return render_template("smartphone-closet.html")

# 会員の切り替えを画面側で見分ける目印（クッキー）。中身は推測できない文字列で、会員IDは読み取れない。
# 画面（mirror-storage-v2.js）は、この目印が変わったら、前の会員の作業途中のデータを読み込む前に消す。
# 画面のJSから読むので HttpOnly にはしない（ログインそのものには使わない。ログインは今までどおりのクッキー）。
WORK_TAG_COOKIE = "mirror_wtag"


@app.after_request
def _member_work_tag(response):
    try:
        has = request.cookies.get(WORK_TAG_COOKIE)
        if current_user.is_authenticated:
            tag = storage_owner.work_tag(current_user.id)
            if has != tag:
                response.set_cookie(
                    WORK_TAG_COOKIE, tag, httponly=False, samesite="Lax",
                    secure=bool(os.environ.get("RENDER")), path="/",
                )
        elif has:
            response.delete_cookie(WORK_TAG_COOKIE, path="/")
    except Exception:
        pass
    return response


@app.after_request
def _no_store_for_member_html(response):
    # ログイン中の会員向けのHTMLは、ブラウザに保管させない（ログアウト・退会のあと、「戻る」で
    # 以前の利用者の画面が見えるのを防ぐ）。画像などの静的ファイルは、これまでどおり。
    try:
        if current_user.is_authenticated and response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
    except Exception:
        pass
    return response


@app.route("/api/storage-owner")
def api_storage_owner():
    # ストレージ・クローゼットの持ち主（ログイン中の会員）のキー。
    # 画面側（mirror-shared.js）はこのキーで、その会員の画像とクローゼットだけを扱う。
    # ログインしていなければ 401（画面側はストレージを使えない状態として扱う）
    if not current_user.is_authenticated:
        return jsonify({"ownerKey": None}), 401
    # 持ち主の印は「保存領域ID（環境）＋会員ID」（common/storage_owner.py）。
    # 本番・テストなど環境が違えば、同じ会員番号でも別の印になる。
    response = jsonify({"ownerKey": storage_owner.owner_key(current_user.id)})
    response.headers["Cache-Control"] = "no-store"
    return response


# ============================================================
# フロント（storage-place.js）が読みに行く、共通画像一覧API
# ============================================================

@app.route("/api/shared-images")
def api_shared_images():
    # 管理者が登録した共通画像を、種類（type）つきで返す。
    #   type は "person"（人物）か "outfit"（服）。?type=person のように絞り込める。
    #   種類が決まっていない画像（旧adminで登録したもの）は配らない。
    wanted = request.args.get("type")
    if wanted not in (None, "", "person", "outfit"):
        return jsonify({"images": [], "error": "type が正しくありません"}), 400
    try:
        result = cloudinary.api.resources_by_tag(SHARED_IMAGE_TAG, tags=True, max_results=500)
        images = []
        for r in result.get("resources", []):
            kind = shared_kind(r)
            if kind is None:
                continue
            if wanted and kind != wanted:
                continue
            images.append({"id": "shared_" + r["public_id"], "dataUrl": r["secure_url"], "type": kind})
        return jsonify({"images": images})
    except Exception as e:
        return jsonify({"images": [], "error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
