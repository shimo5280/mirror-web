"""
shop_admin.py
------------------------------------------------------------
無料ショップ「LUMIÈRE by ミラー」の、管理者用の商品登録・管理と、ショップ画面に渡す公開API。

ブループリントは2つ：
  shop_admin_bp  /admin/shop/...   管理者専用（商品・カテゴリの登録・編集・削除・公開切り替え）
  shop_api_bp    /api/shop/items   誰でも読める。「公開」の商品だけを、売り場ごとに返す

管理者の確認は、既存の admin.py の admin_required（セッションの admin_user_id）をそのまま使う。
新しいログインは作らない。画面側の制限だけでなく、すべての管理用ルートで、
サーバー側がこの確認をする（一般ユーザーのログインでは通れない）。

既存のファイル（admin.py / models.py）は変更していない。
・商品画像は、Cloudinaryの専用の場所（mirror_shop/）に、専用のタグ（mirror_shop）で保存する。
  共通画像（luna_shared）とは別なので、ルナの共通画像には混ざらない。
・DBのテーブルは、shop_models.py（マイグレーション d5a2b8e41f07 で作成）。
"""

import os
import uuid
from functools import wraps

import cloudinary.uploader
from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from admin import _validate_upload, admin_required, current_admin
from extensions import db
from shop_models import KIND_LABELS, KIND_NORMAL, ShopCategory, ShopItem

shop_admin_bp = Blueprint("shop_admin", __name__, url_prefix="/admin/shop")
shop_api_bp = Blueprint("shop_api", __name__, url_prefix="/api/shop")

# Cloudinaryの保存先（共通画像の luna_shared とは別）
SHOP_FOLDER = "mirror_shop"
SHOP_TAG = "mirror_shop"

MAX_ITEM_NAME = 60
MAX_DESCRIPTION = 80
MAX_CATEGORY_NAME = 40
MAX_PRICE = 1_000_000
MAX_ORDER = 9999

# 「仮の6系統を作る」ボタンで作る名前（第1段階のショップ画面の仮データと同じ。後から自由に変更できる）
PROVISIONAL_CATEGORIES = [
    "デイリーフェミニン",
    "オケージョン",
    "カジュアル",
    "ナチュラル",
    "ストリート",
    "モード",
]


# ------------------------------------------------------------
# 権限と、テーブルの準備確認
# ------------------------------------------------------------

def _tables_ready():
    """ショップ用のテーブルが、DBにあるか（マイグレーション未適用なら False）。"""
    try:
        db.session.query(ShopCategory.id).first()
        db.session.query(ShopItem.id).first()
        return True
    except SQLAlchemyError:
        db.session.rollback()
        return False


def shop_admin_required(view):
    """管理者であること（サーバー側で確認）＋ ショップ用テーブルがあること。"""

    @wraps(view)
    def checked(*args, **kwargs):
        if not _tables_ready():
            return render_template("admin/shop/not_ready.html", admin=current_admin()), 503
        return view(*args, **kwargs)

    # 先に、管理者かどうかを確認する（管理者でなければ、テーブルの有無も知らせず、ログインへ）
    return admin_required(checked)


# ------------------------------------------------------------
# 画像（Cloudinary）
# ------------------------------------------------------------

def _looks_like_image(file):
    """拡張子や申告だけでなく、中身の先頭も画像（png / jpg / gif / webp）か確認する。"""
    head = file.stream.read(12)
    file.stream.seek(0)
    return (
        head.startswith(b"\x89PNG\r\n\x1a\n")
        or head.startswith(b"\xff\xd8\xff")
        or head[:6] in (b"GIF87a", b"GIF89a")
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    )


def _check_image_file(file):
    """アップロードされた画像として問題が無ければ None、あれば画面に出す文言を返す。"""
    problem = _validate_upload(file)
    if problem:
        return problem
    if not _looks_like_image(file):
        return "画像ファイルを選んでください（中身が画像ではありません）。"
    return None


def _upload_image(file):
    """Cloudinaryに保存して、(画像のURL, public_id) を返す。失敗したら例外。"""
    public_id = f"{SHOP_FOLDER}/{uuid.uuid4().hex}"
    result = cloudinary.uploader.upload(
        file,
        public_id=public_id,
        tags=[SHOP_TAG],
        resource_type="image",
        overwrite=False,
    )
    return result["secure_url"], result.get("public_id") or public_id


def _destroy_image(public_id):
    """Cloudinaryから画像を消す（できなくても処理は止めない）。消せたかどうかを返す。
    DBに保存してある public_id だけを対象にし、ショップ用の場所の外は触らない。"""
    if not public_id or not public_id.startswith(SHOP_FOLDER + "/"):
        return False
    try:
        cloudinary.uploader.destroy(public_id, invalidate=True)
        return True
    except Exception:
        return False


# ------------------------------------------------------------
# 入力の確認
# ------------------------------------------------------------

def _to_int(text, low, high):
    """整数にできて、low〜high の範囲ならその数を、そうでなければ None を返す。"""
    try:
        value = int(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if low <= value <= high else None


def _parse_item_form(form):
    """商品フォームの入力を確認する。(値の辞書, エラー文) を返す。エラーが無ければ後者は None。"""
    name = (form.get("name") or "").strip()
    if not name:
        return None, "商品名を入力してください。"
    if len(name) > MAX_ITEM_NAME:
        return None, f"商品名は{MAX_ITEM_NAME}文字以内にしてください。"

    category_id = _to_int(form.get("category_id"), 1, 2**31 - 1)
    category = db.session.get(ShopCategory, category_id) if category_id else None
    if category is None:
        return None, "系統（カテゴリ）を選んでください。"

    kind = form.get("kind") or KIND_NORMAL
    if kind not in KIND_LABELS:
        return None, "種類は「普通の服」か「コスプレ風」から選んでください。"

    description = (form.get("description") or "").strip()
    if len(description) > MAX_DESCRIPTION:
        return None, f"商品説明は{MAX_DESCRIPTION}文字以内にしてください。"

    price_text = (form.get("price") or "").strip()
    if price_text == "":
        price = 0
    else:
        price = _to_int(price_text, 0, MAX_PRICE)
        if price is None:
            return None, f"価格は0〜{MAX_PRICE}の整数で入力してください（無料は0）。"

    order_text = (form.get("sort_order") or "").strip()
    sort_order = None
    if order_text != "":
        sort_order = _to_int(order_text, 0, MAX_ORDER)
        if sort_order is None:
            return None, f"表示順は0〜{MAX_ORDER}の整数で入力してください。"

    return {
        "name": name,
        "category": category,
        "kind": kind,
        "description": description or None,
        "price": price,
        "sort_order": sort_order,
        "is_published": form.get("is_published") == "on",
    }, None


def _next_item_order(category_id):
    top = db.session.query(func.max(ShopItem.sort_order)).filter(ShopItem.category_id == category_id).scalar()
    return (top or 0) + 1


def _next_category_order():
    top = db.session.query(func.max(ShopCategory.sort_order)).scalar()
    return (top or 0) + 1


def _categories():
    return ShopCategory.query.order_by(ShopCategory.sort_order, ShopCategory.id).all()


# ------------------------------------------------------------
# 管理画面：商品の一覧
# ------------------------------------------------------------

@shop_admin_bp.route("", methods=["GET"])
@shop_admin_bp.route("/", methods=["GET"])
@shop_admin_required
def index():
    groups = []
    for category in _categories():
        items = category.items.order_by(ShopItem.sort_order, ShopItem.id).all()
        groups.append({"category": category, "items": items})
    total = sum(len(g["items"]) for g in groups)
    published = sum(1 for g in groups for i in g["items"] if i.is_published)
    return render_template(
        "admin/shop/index.html",
        groups=groups,
        total=total,
        published=published,
        kind_labels=KIND_LABELS,
        admin=current_admin(),
    )


# ------------------------------------------------------------
# 管理画面：商品の登録
# ------------------------------------------------------------

@shop_admin_bp.route("/items/new", methods=["GET", "POST"])
@shop_admin_required
def item_new():
    categories = _categories()
    if not categories:
        flash("先に、系統（カテゴリ）を作ってください。")
        return redirect(url_for("shop_admin.categories"))

    if request.method == "POST":
        values, problem = _parse_item_form(request.form)
        file = request.files.get("image")
        if problem is None:
            problem = _check_image_file(file)
        if problem:
            flash(problem)
            return render_template(
                "admin/shop/item_form.html",
                item=None,
                form=request.form,
                categories=categories,
                kind_labels=KIND_LABELS,
                admin=current_admin(),
            ), 400

        try:
            image_url, public_id = _upload_image(file)
        except Exception as e:
            flash(f"画像のアップロードに失敗しました: {e}")
            return render_template(
                "admin/shop/item_form.html",
                item=None,
                form=request.form,
                categories=categories,
                kind_labels=KIND_LABELS,
                admin=current_admin(),
            ), 502

        category = values["category"]
        item = ShopItem(
            category_id=category.id,
            name=values["name"],
            description=values["description"],
            price=values["price"],
            kind=values["kind"],
            image_url=image_url,
            image_public_id=public_id,
            is_published=values["is_published"],
            sort_order=values["sort_order"] if values["sort_order"] is not None else _next_item_order(category.id),
        )
        try:
            db.session.add(item)
            db.session.commit()
        except Exception:
            db.session.rollback()
            _destroy_image(public_id)  # DBに入らなかったので、アップロードした画像も片付ける
            flash("登録に失敗しました。もう一度お試しください。")
            return redirect(url_for("shop_admin.item_new"))

        flash(f"「{item.name}」を登録しました（{'公開中' if item.is_published else '非公開'}）。")
        return redirect(url_for("shop_admin.index"))

    return render_template(
        "admin/shop/item_form.html",
        item=None,
        form={},
        categories=categories,
        kind_labels=KIND_LABELS,
        admin=current_admin(),
    )


# ------------------------------------------------------------
# 管理画面：商品の編集（画像の変更を含む）
# ------------------------------------------------------------

@shop_admin_bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
@shop_admin_required
def item_edit(item_id):
    item = db.session.get(ShopItem, item_id)
    if item is None:
        flash("その商品は見つかりませんでした。")
        return redirect(url_for("shop_admin.index"))
    categories = _categories()

    if request.method == "POST":
        values, problem = _parse_item_form(request.form)
        file = request.files.get("image")
        has_new_image = bool(file and file.filename)
        if problem is None and has_new_image:
            problem = _check_image_file(file)
        if problem:
            flash(problem)
            return render_template(
                "admin/shop/item_form.html",
                item=item,
                form=request.form,
                categories=categories,
                kind_labels=KIND_LABELS,
                admin=current_admin(),
            ), 400

        new_url = new_public_id = None
        old_public_id = item.image_public_id
        if has_new_image:
            try:
                new_url, new_public_id = _upload_image(file)
            except Exception as e:
                flash(f"画像のアップロードに失敗しました: {e}")
                return render_template(
                    "admin/shop/item_form.html",
                    item=item,
                    form=request.form,
                    categories=categories,
                    kind_labels=KIND_LABELS,
                    admin=current_admin(),
                ), 502

        category = values["category"]
        moved = category.id != item.category_id
        old_order = item.sort_order
        item.name = values["name"]
        item.description = values["description"]
        item.price = values["price"]
        item.kind = values["kind"]
        item.is_published = values["is_published"]
        item.category_id = category.id
        # 編集画面の「表示順」には、いまの値が入っている。系統を変えたとき、その値を自分で変えていなければ
        # （空、または元のまま）、移動先の最後に並べる。自分で別の値を入れたときは、その値を使う。
        if moved and (values["sort_order"] is None or values["sort_order"] == old_order):
            item.sort_order = _next_item_order(category.id)
        elif values["sort_order"] is not None:
            item.sort_order = values["sort_order"]
        if has_new_image:
            item.image_url = new_url
            item.image_public_id = new_public_id

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            if new_public_id:
                _destroy_image(new_public_id)  # 保存できなかったので、新しい画像は片付ける（元の画像は残る）
            flash("保存に失敗しました。もう一度お試しください。")
            return redirect(url_for("shop_admin.item_edit", item_id=item_id))

        if has_new_image:
            _destroy_image(old_public_id)  # 新しい画像に替わったので、古い画像を片付ける
        flash(f"「{item.name}」を保存しました。")
        return redirect(url_for("shop_admin.index"))

    return render_template(
        "admin/shop/item_form.html",
        item=item,
        form={},
        categories=categories,
        kind_labels=KIND_LABELS,
        admin=current_admin(),
    )


# ------------------------------------------------------------
# 管理画面：公開・非公開の切り替え
# ------------------------------------------------------------

@shop_admin_bp.route("/items/<int:item_id>/toggle", methods=["POST"])
@shop_admin_required
def item_toggle(item_id):
    item = db.session.get(ShopItem, item_id)
    if item is None:
        flash("その商品は見つかりませんでした。")
        return redirect(url_for("shop_admin.index"))
    item.is_published = not item.is_published
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("切り替えに失敗しました。もう一度お試しください。")
        return redirect(url_for("shop_admin.index"))
    flash(f"「{item.name}」を{'公開しました' if item.is_published else '非公開にしました（ショップには出ません）'}。")
    return redirect(url_for("shop_admin.index"))


# ------------------------------------------------------------
# 管理画面：商品の削除（確認画面つき）
# ------------------------------------------------------------

@shop_admin_bp.route("/items/<int:item_id>/delete", methods=["GET", "POST"])
@shop_admin_required
def item_delete(item_id):
    item = db.session.get(ShopItem, item_id)
    if item is None:
        flash("その商品は見つかりませんでした。")
        return redirect(url_for("shop_admin.index"))

    if request.method == "POST":
        name = item.name
        public_id = item.image_public_id
        try:
            db.session.delete(item)
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("削除に失敗しました。もう一度お試しください。")
            return redirect(url_for("shop_admin.index"))
        if _destroy_image(public_id):
            flash(f"「{name}」を削除しました。")
        else:
            flash(f"「{name}」を削除しました（Cloudinary上の画像は削除できなかったため、残っています）。")
        return redirect(url_for("shop_admin.index"))

    # GET：削除してよいかの確認画面（まだ何も消えない）
    return render_template(
        "admin/shop/item_delete.html",
        item=item,
        kind_labels=KIND_LABELS,
        admin=current_admin(),
    )


# ------------------------------------------------------------
# 管理画面：カテゴリ（系統）の管理
# ------------------------------------------------------------

@shop_admin_bp.route("/categories", methods=["GET"])
@shop_admin_required
def categories():
    rows = []
    for category in _categories():
        total = category.items.count()
        published = category.items.filter(ShopItem.is_published.is_(True)).count()
        rows.append({"category": category, "total": total, "published": published})
    return render_template(
        "admin/shop/categories.html",
        rows=rows,
        provisional=PROVISIONAL_CATEGORIES,
        max_name=MAX_CATEGORY_NAME,
        admin=current_admin(),
    )


def _category_name_problem(name, exclude_id=None):
    name = (name or "").strip()
    if not name:
        return None, "系統の名前を入力してください。"
    if len(name) > MAX_CATEGORY_NAME:
        return None, f"系統の名前は{MAX_CATEGORY_NAME}文字以内にしてください。"
    query = ShopCategory.query.filter(func.lower(ShopCategory.name) == name.lower())
    if exclude_id is not None:
        query = query.filter(ShopCategory.id != exclude_id)
    if query.first() is not None:
        return None, "同じ名前の系統がすでにあります。"
    return name, None


@shop_admin_bp.route("/categories/new", methods=["POST"])
@shop_admin_required
def category_new():
    name, problem = _category_name_problem(request.form.get("name"))
    if problem:
        flash(problem)
        return redirect(url_for("shop_admin.categories"))
    order_text = (request.form.get("sort_order") or "").strip()
    order = _to_int(order_text, 0, MAX_ORDER) if order_text else _next_category_order()
    if order is None:
        flash(f"表示順は0〜{MAX_ORDER}の整数で入力してください。")
        return redirect(url_for("shop_admin.categories"))
    try:
        db.session.add(ShopCategory(name=name, sort_order=order))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("同じ名前の系統がすでにあります。")
        return redirect(url_for("shop_admin.categories"))
    except Exception:
        db.session.rollback()
        flash("作成に失敗しました。もう一度お試しください。")
        return redirect(url_for("shop_admin.categories"))
    flash(f"系統「{name}」を作りました。")
    return redirect(url_for("shop_admin.categories"))


@shop_admin_bp.route("/categories/seed", methods=["POST"])
@shop_admin_required
def category_seed():
    """系統が1つも無いときだけ、仮の6系統をまとめて作る（既にあるときは何もしない）。"""
    if ShopCategory.query.first() is not None:
        flash("すでに系統があるため、仮の6系統は作りませんでした。")
        return redirect(url_for("shop_admin.categories"))
    try:
        for index, name in enumerate(PROVISIONAL_CATEGORIES, start=1):
            db.session.add(ShopCategory(name=name, sort_order=index))
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("作成に失敗しました。もう一度お試しください。")
        return redirect(url_for("shop_admin.categories"))
    flash("仮の6系統を作りました。名前や順番は、あとから変えられます。")
    return redirect(url_for("shop_admin.categories"))


@shop_admin_bp.route("/categories/<int:category_id>/edit", methods=["POST"])
@shop_admin_required
def category_edit(category_id):
    category = db.session.get(ShopCategory, category_id)
    if category is None:
        flash("その系統は見つかりませんでした。")
        return redirect(url_for("shop_admin.categories"))
    name, problem = _category_name_problem(request.form.get("name"), exclude_id=category_id)
    if problem:
        flash(problem)
        return redirect(url_for("shop_admin.categories"))
    order = _to_int(request.form.get("sort_order"), 0, MAX_ORDER)
    if order is None:
        flash(f"表示順は0〜{MAX_ORDER}の整数で入力してください。")
        return redirect(url_for("shop_admin.categories"))
    category.name = name
    category.sort_order = order
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("同じ名前の系統がすでにあります。")
        return redirect(url_for("shop_admin.categories"))
    except Exception:
        db.session.rollback()
        flash("保存に失敗しました。もう一度お試しください。")
        return redirect(url_for("shop_admin.categories"))
    flash(f"系統「{name}」を保存しました。")
    return redirect(url_for("shop_admin.categories"))


@shop_admin_bp.route("/categories/<int:category_id>/delete", methods=["GET", "POST"])
@shop_admin_required
def category_delete(category_id):
    category = db.session.get(ShopCategory, category_id)
    if category is None:
        flash("その系統は見つかりませんでした。")
        return redirect(url_for("shop_admin.categories"))

    count = category.items.count()
    if count:
        # 商品が残っている系統は消せない（商品を巻き込んで消さない）
        flash(f"系統「{category.name}」には商品が{count}着あるため、削除できません。先に商品を別の系統へ移すか、削除してください。")
        return redirect(url_for("shop_admin.categories"))

    if request.method == "POST":
        name = category.name
        try:
            db.session.delete(category)
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("削除に失敗しました。もう一度お試しください。")
            return redirect(url_for("shop_admin.categories"))
        flash(f"系統「{name}」を削除しました。")
        return redirect(url_for("shop_admin.categories"))

    return render_template("admin/shop/category_delete.html", category=category, admin=current_admin())


# ------------------------------------------------------------
# ショップ画面に渡す公開API（誰でも読める。公開の商品だけ）
# ------------------------------------------------------------

@shop_api_bp.route("/items", methods=["GET"])
def public_items():
    """公開中の商品だけを、売り場（系統）ごとにまとめて返す。
    ショップ画面（static/js/shop.js）の表示データと同じ形：
      {"floors": [{"id", "name", "items": [{"id", "name", "spec", "description", "price", "kind", "image"}]}]}
    公開の商品が1つも無い系統は、返さない。テーブルが未作成などで読めないときは 503。"""
    try:
        rows = (
            db.session.query(ShopItem, ShopCategory)
            .join(ShopCategory, ShopItem.category_id == ShopCategory.id)
            .filter(ShopItem.is_published.is_(True))
            .order_by(ShopCategory.sort_order, ShopCategory.id, ShopItem.sort_order, ShopItem.id)
            .all()
        )
    except SQLAlchemyError:
        db.session.rollback()
        response = jsonify({"floors": [], "error": "shop-unavailable"})
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    floors = []
    by_id = {}
    for item, category in rows:
        floor = by_id.get(category.id)
        if floor is None:
            floor = {"id": category.id, "name": category.name, "items": []}
            by_id[category.id] = floor
            floors.append(floor)
        floor["items"].append(
            {
                "id": item.id,
                "name": item.name,
                "spec": item.description or "",
                "description": item.description or "",
                "price": item.price,
                "kind": item.kind,
                "image": item.image_url,
            }
        )

    response = jsonify({"floors": floors})
    # 公開・非公開の切り替えを、すぐ画面に反映させる
    response.headers["Cache-Control"] = "no-store"
    return response
