"""
admin.py
------------------------------------------------------------
管理者用の仕組み（新ストレージ V2 に合わせて作り直したもの）。

・一般ユーザー（auth.py / User / Flask-Login）とは完全に別。
  管理者の状態はセッションの "admin_user_id" だけで持ち、
  一般ユーザーのログインとは行き来できない。
・最初の管理者は /admin/setup から登録する。ただし
    - 環境変数 ADMIN_SETUP_TOKEN（サーバー側だけに置く）を知っている人だけ
    - 管理者が1人もいない間だけ
  通れる。管理者ができたら /admin/setup は閉じる。
  パスワードもセットアップコードも、ソースコードには書かない。
・管理者は、ルナで全ユーザーに出す共通画像を「人物」か「服」を
  必ず選んで登録する。画像はCloudinaryに、種類のタグ付きで保存する
  （各ユーザーのV2はブラウザ内の保存領域でサーバーから入れられないため、
    ルナで選ばれた時にV2へ person / outfit として取り込む）。
・種類のタグが無い画像（旧adminで登録したもの）は「未分類」として
  管理者画面にだけ出し、分類されるまでユーザーには配らない。
"""

import hmac
import os
import time
from functools import wraps

import cloudinary.api
import cloudinary.uploader
from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import AdminUser

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

# 全ユーザー共通で配る画像に付けるCloudinaryタグ（旧adminと同じ）。
SHARED_IMAGE_TAG = "luna_shared"
SHARED_FOLDER = "luna_shared"

# 画像の種類（MirrorStorageV2 の type と同じ名前）→ Cloudinaryのタグ
KIND_TAGS = {
    "person": "luna_shared_person",  # 人物
    "outfit": "luna_shared_outfit",  # 服
}
KIND_LABELS = {"person": "人物", "outfit": "服"}

SESSION_KEY = "admin_user_id"
MIN_PASSWORD_LENGTH = 10
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

# ログインの失敗が続いたら、しばらく受け付けない（IPごと・サーバー1台ぶんの簡易な制限）
_FAILED = {}
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60

# ユーザー名が存在しない場合も同じ時間をかけるためのダミー
_DUMMY_HASH = generate_password_hash("dummy-password-for-timing")


# ------------------------------------------------------------
# 共通の小さな道具
# ------------------------------------------------------------

def shared_kind(resource):
    """Cloudinaryの画像1件から、"person" / "outfit" を返す。種類が決まっていなければ None。"""
    tags = set(resource.get("tags") or [])
    is_person = KIND_TAGS["person"] in tags
    is_outfit = KIND_TAGS["outfit"] in tags
    if is_person and not is_outfit:
        return "person"
    if is_outfit and not is_person:
        return "outfit"
    return None


def current_admin():
    admin_id = session.get(SESSION_KEY)
    if not admin_id:
        return None
    return db.session.get(AdminUser, admin_id)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_admin() is None:
            session.pop(SESSION_KEY, None)
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)

    return wrapped


def _client_key():
    return request.remote_addr or "unknown"


def _is_locked():
    entry = _FAILED.get(_client_key())
    if not entry:
        return False
    count, first = entry
    if time.time() - first > LOCK_SECONDS:
        _FAILED.pop(_client_key(), None)
        return False
    return count >= MAX_FAILS


def _record_failure():
    key = _client_key()
    count, first = _FAILED.get(key, (0, time.time()))
    if time.time() - first > LOCK_SECONDS:
        count, first = 0, time.time()
    _FAILED[key] = (count + 1, first)
    if count + 1 == MAX_FAILS:
        # 運営管理：管理者ログインが止まった瞬間を記録（緊急・すぐ通知）。ログインの動きは変えない
        try:
            import ops
            ops.record("admin_login_locked")
        except Exception:  # noqa: BLE001
            pass


def _admin_exists():
    return db.session.query(AdminUser.id).first() is not None


# ------------------------------------------------------------
# 最初の管理者の登録（管理者が1人もいない間だけ）
# ------------------------------------------------------------

@admin_bp.route("/setup", methods=["GET", "POST"])
def setup():
    if _admin_exists():
        # 管理者がいる：入口は閉じる（存在も知らせない）
        return redirect(url_for("admin.login"))

    setup_token = os.environ.get("ADMIN_SETUP_TOKEN", "")
    if not setup_token:
        # サーバーにセットアップコードが設定されていない：誰も登録できない
        return render_template("admin/setup.html", closed=True), 403

    if _is_locked():
        flash("しばらくしてからもう一度お試しください。")
        return render_template("admin/setup.html", closed=False), 429

    if request.method == "POST":
        token = request.form.get("setup_token", "")
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        if not hmac.compare_digest(token.encode("utf-8"), setup_token.encode("utf-8")):
            _record_failure()
            flash("セットアップコードが違います。")
            return redirect(url_for("admin.setup"))
        if not (3 <= len(username) <= 64):
            flash("ログイン名は3〜64文字にしてください。")
            return redirect(url_for("admin.setup"))
        if len(password) < MIN_PASSWORD_LENGTH:
            flash(f"パスワードは{MIN_PASSWORD_LENGTH}文字以上にしてください。")
            return redirect(url_for("admin.setup"))
        if password != password_confirm:
            flash("パスワードが一致しません。")
            return redirect(url_for("admin.setup"))

        try:
            # 最初の1人は id=1 に固定する。同時に2人が登録しようとしても、
            # 2人目は主キーの重複で必ず失敗するので、管理者は1人しか作れない。
            admin = AdminUser(id=1, username=username)
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return redirect(url_for("admin.login"))
        except Exception:
            db.session.rollback()
            flash("登録に失敗しました。もう一度お試しください。")
            return redirect(url_for("admin.setup"))

        _FAILED.pop(_client_key(), None)
        session.clear()
        session[SESSION_KEY] = admin.id
        flash("管理者を登録しました。")
        return redirect(url_for("admin_home.home"))

    return render_template("admin/setup.html", closed=False)


# ------------------------------------------------------------
# ログイン・ログアウト
# ------------------------------------------------------------

@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if not _admin_exists():
        return redirect(url_for("admin.setup"))
    if current_admin() is not None:
        return redirect(url_for("admin_home.home"))

    if _is_locked():
        flash("ログインに続けて失敗したため、しばらくお待ちください。")
        return render_template("admin/login.html"), 429

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        admin = AdminUser.query.filter_by(username=username).first()
        if admin is None:
            # 存在しないユーザー名でも、同じ時間をかけて同じ文言を返す
            check_password_hash(_DUMMY_HASH, password)
            ok = False
        else:
            ok = admin.check_password(password)

        if not ok:
            _record_failure()
            flash("ログイン名またはパスワードが違います。")
            return redirect(url_for("admin.login"))

        _FAILED.pop(_client_key(), None)
        session.clear()
        session[SESSION_KEY] = admin.id
        return redirect(url_for("admin_home.home"))

    return render_template("admin/login.html")


@admin_bp.route("/logout", methods=["POST"])
def logout():
    session.pop(SESSION_KEY, None)
    return redirect(url_for("admin.login"))


# ------------------------------------------------------------
# 共通画像の登録・一覧・分類・削除
# ------------------------------------------------------------

def _validate_upload(file):
    """画像として受け付けてよいファイルか。問題があれば、画面に出す文言を返す。"""
    if not file or file.filename == "":
        return "画像ファイルを選んでください。"
    extension = os.path.splitext(file.filename)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        return "画像ファイル（png / jpg / webp / gif）を選んでください。"
    if not (file.mimetype or "").startswith("image/"):
        return "画像ファイルを選んでください。"
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > MAX_UPLOAD_BYTES:
        return "画像が大きすぎます（10MBまで）。"
    return None


@admin_bp.route("", methods=["GET", "POST"])
@admin_bp.route("/", methods=["GET", "POST"])
@admin_required
def panel():
    if request.method == "POST":
        kind = request.form.get("kind", "")
        if kind not in KIND_TAGS:
            # 人物か服かを選んでいない：登録しない（種類のない画像は作らない）
            flash("「人物」か「服」のどちらかを選んでください。")
            return redirect(url_for("admin.panel"))

        file = request.files.get("image")
        problem = _validate_upload(file)
        if problem:
            flash(problem)
            return redirect(url_for("admin.panel"))

        try:
            cloudinary.uploader.upload(
                file,
                folder=SHARED_FOLDER,
                tags=[SHARED_IMAGE_TAG, KIND_TAGS[kind]],
            )
            flash(f"{KIND_LABELS[kind]}として登録しました。")
        except Exception as e:
            flash(f"アップロードに失敗しました: {e}")

        return redirect(url_for("admin.panel"))

    groups = {"person": [], "outfit": [], "unclassified": []}
    try:
        result = cloudinary.api.resources_by_tag(
            SHARED_IMAGE_TAG, tags=True, max_results=500
        )
        for resource in result.get("resources", []):
            groups[shared_kind(resource) or "unclassified"].append(resource)
    except Exception as e:
        flash(f"一覧の取得に失敗しました: {e}")

    return render_template("admin/panel.html", groups=groups, admin=current_admin())


def _check_shared_public_id(public_id):
    # 共通画像のフォルダの中の画像だけを扱う（ほかのCloudinary上の画像には触れない）
    if not public_id.startswith(SHARED_FOLDER + "/"):
        abort(404)


@admin_bp.route("/classify/<path:public_id>", methods=["POST"])
@admin_required
def classify(public_id):
    """旧adminで登録した「未分類」の画像に、人物か服の種類を付ける。"""
    _check_shared_public_id(public_id)
    kind = request.form.get("kind", "")
    if kind not in KIND_TAGS:
        flash("「人物」か「服」のどちらかを選んでください。")
        return redirect(url_for("admin.panel"))

    try:
        other = KIND_TAGS["outfit" if kind == "person" else "person"]
        cloudinary.uploader.remove_tag(other, [public_id])
        cloudinary.uploader.add_tag(KIND_TAGS[kind], [public_id])
        flash(f"{KIND_LABELS[kind]}にしました。")
    except Exception as e:
        flash(f"種類を付けられませんでした: {e}")

    return redirect(url_for("admin.panel"))


@admin_bp.route("/delete/<path:public_id>", methods=["POST"])
@admin_required
def delete_image(public_id):
    _check_shared_public_id(public_id)
    try:
        cloudinary.uploader.destroy(public_id)
        flash("削除しました。")
    except Exception as e:
        flash(f"削除に失敗しました: {e}")

    return redirect(url_for("admin.panel"))
