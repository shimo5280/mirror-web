"""
announcement.py
------------------------------------------------------------
「お知らせ」機能の画面・API。ブループリントは2つ：
  announcement_bp        /announcements         ログイン中の会員が使う（一覧・既読・未読数）
  announcement_admin_bp  /admin/announcements   管理者専用（作成・編集・削除・公開/非公開）

・既存のファイルは変更していない。管理者の認証は、既存 admin.py の admin_required を
  そのまま使う（新しいログインは作らない）。会員の認証は flask_login の login_required。
・外部メール・プッシュ通知は使わない。公開すると、ログイン中の会員全員のスマホの
  「お知らせ」アイコンに、未読の赤い数字として出る。ミラーの中だけで完結する。
・本文は、そのまま文字として表示する（HTMLとしては解釈しない）ので、管理者が
  タグを書いても画面は壊れない。
・日時はDBにはUTCで保存し、画面には日本時間（JST）で表示する。
"""

from datetime import datetime, timedelta

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from admin import admin_required, current_admin
from announcement_models import BODY_MAX, TITLE_MAX, Announcement, AnnouncementRead
from extensions import db

announcement_bp = Blueprint("announcement", __name__, url_prefix="/announcements")
announcement_admin_bp = Blueprint("announcement_admin", __name__, url_prefix="/admin/announcements")

JST = timedelta(hours=9)


def format_jst(dt):
    """DB（UTC）の日時を、画面用の日本時間の文字列にする。"""
    if not dt:
        return ""
    return (dt + JST).strftime("%Y/%m/%d %H:%M")


def count_published():
    """公開中のお知らせの件数（管理者ホームの表示用）。読めなければ None。"""
    try:
        return db.session.query(db.func.count(Announcement.id)).filter(Announcement.is_published.is_(True)).scalar()
    except SQLAlchemyError:
        db.session.rollback()
        return None


def unread_count_for(user_id):
    """その会員の未読件数（公開中で、その会員の既読の行がないもの）。"""
    read_ids = db.session.query(AnnouncementRead.announcement_id).filter(AnnouncementRead.user_id == user_id)
    return (
        db.session.query(db.func.count(Announcement.id))
        .filter(Announcement.is_published.is_(True), ~Announcement.id.in_(read_ids))
        .scalar()
    )


# =========================================================
# 会員側
# =========================================================
@announcement_bp.route("")
@login_required
def index():
    items = (
        Announcement.query.filter(Announcement.is_published.is_(True))
        .order_by(Announcement.published_at.desc(), Announcement.id.desc())
        .all()
    )
    read_ids = {
        r.announcement_id
        for r in AnnouncementRead.query.filter_by(user_id=current_user.id).all()
    }
    rows = [
        {
            "id": a.id,
            "title": a.title,
            "body": a.body,
            "date": format_jst(a.published_at or a.created_at),
            "unread": a.id not in read_ids,
        }
        for a in items
    ]
    return render_template("announcements.html", rows=rows, unread=sum(1 for r in rows if r["unread"]))


@announcement_bp.route("/unread-count")
@login_required
def unread_count():
    try:
        count = unread_count_for(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        count = 0  # 表がまだ無い等でも、スマホ画面は壊さない（バッジを出さないだけ）
    resp = jsonify({"count": int(count or 0)})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@announcement_bp.route("/<int:announcement_id>/read", methods=["POST"])
@login_required
def mark_read(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None or not a.is_published:
        abort(404)  # 非公開・存在しないお知らせは、会員には「無い」ものとして扱う
    exists = AnnouncementRead.query.filter_by(user_id=current_user.id, announcement_id=a.id).first()
    if exists is None:
        db.session.add(AnnouncementRead(user_id=current_user.id, announcement_id=a.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()  # ほぼ同時に2回開いても、すでに既読ならそれでよい
    return jsonify({"ok": True, "unread": int(unread_count_for(current_user.id) or 0)})


# =========================================================
# 管理者側
# =========================================================
def _read_form():
    title = (request.form.get("title") or "").strip()
    body = (request.form.get("body") or "").strip()
    publish = request.form.get("is_published") == "1"
    error = None
    if not title:
        error = "タイトルを入力してください。"
    elif len(title) > TITLE_MAX:
        error = f"タイトルは{TITLE_MAX}文字までです。"
    elif not body:
        error = "本文を入力してください。"
    elif len(body) > BODY_MAX:
        error = f"本文は{BODY_MAX}文字までです。"
    return title, body, publish, error


def _set_published(a, publish):
    a.is_published = publish
    if publish and a.published_at is None:
        a.published_at = datetime.utcnow()


@announcement_admin_bp.route("")
@admin_required
def admin_index():
    items = Announcement.query.order_by(Announcement.created_at.desc(), Announcement.id.desc()).all()
    rows = [
        {
            "id": a.id,
            "title": a.title,
            "published": a.is_published,
            "posted": format_jst(a.published_at),
            "created": format_jst(a.created_at),
            "readers": AnnouncementRead.query.filter_by(announcement_id=a.id).count(),
        }
        for a in items
    ]
    return render_template("admin/announcements.html", admin=current_admin(), rows=rows)


@announcement_admin_bp.route("/new", methods=["GET", "POST"])
@admin_required
def admin_new():
    if request.method == "POST":
        title, body, publish, error = _read_form()
        if error:
            flash(error)
            return render_template(
                "admin/announcement_form.html", admin=current_admin(), item=None,
                form={"title": title, "body": body, "publish": publish},
                title_max=TITLE_MAX, body_max=BODY_MAX,
            ), 400
        a = Announcement(title=title, body=body)
        _set_published(a, publish)
        db.session.add(a)
        db.session.commit()
        flash("お知らせを公開しました。" if publish else "お知らせを下書き（非公開）で保存しました。")
        return redirect(url_for("announcement_admin.admin_index"))
    return render_template(
        "admin/announcement_form.html", admin=current_admin(), item=None,
        form={"title": "", "body": "", "publish": True},
        title_max=TITLE_MAX, body_max=BODY_MAX,
    )


@announcement_admin_bp.route("/<int:announcement_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        abort(404)
    if request.method == "POST":
        title, body, publish, error = _read_form()
        if error:
            flash(error)
            return render_template(
                "admin/announcement_form.html", admin=current_admin(), item=a,
                form={"title": title, "body": body, "publish": publish},
                title_max=TITLE_MAX, body_max=BODY_MAX,
            ), 400
        a.title, a.body = title, body
        _set_published(a, publish)
        db.session.commit()
        flash("お知らせを更新しました。")
        return redirect(url_for("announcement_admin.admin_index"))
    return render_template(
        "admin/announcement_form.html", admin=current_admin(), item=a,
        form={"title": a.title, "body": a.body, "publish": a.is_published},
        title_max=TITLE_MAX, body_max=BODY_MAX,
    )


@announcement_admin_bp.route("/<int:announcement_id>/toggle", methods=["POST"])
@admin_required
def admin_toggle(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        abort(404)
    _set_published(a, not a.is_published)
    db.session.commit()
    flash("公開しました。" if a.is_published else "非公開にしました。")
    return redirect(url_for("announcement_admin.admin_index"))


@announcement_admin_bp.route("/<int:announcement_id>/delete", methods=["POST"])
@admin_required
def admin_delete(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        abort(404)
    db.session.delete(a)
    db.session.commit()
    flash("お知らせを削除しました。")
    return redirect(url_for("announcement_admin.admin_index"))
