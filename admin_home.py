"""
admin_home.py
------------------------------------------------------------
管理者ホーム（/admin/home）。管理画面への入口を1枚にまとめるだけのページ。

・認証は新しく作らない。既存 admin.py の admin_required（セッションの admin_user_id）をそのまま使う。
  ログインも /admin/login の1か所のまま。一般会員のログインでは入れない。
・各管理機能（共通画像 /admin、ショップ /admin/shop、お問い合わせ /admin/feedback、通知設定、運営管理 /admin/ops）は
  作り直していない。ここは、そこへのリンクと、数字の表示だけ。
・DBは変更しない。表示する件数は、読み取るだけ。表がまだ無い環境でも、ホームは開く（件数は「—」）。
"""

from flask import Blueprint, render_template
from sqlalchemy.exc import SQLAlchemyError

from admin import admin_required, current_admin
from announcement import count_published
from extensions import db
from feedback_models import STATUS_NEW, FeedbackSubmission

admin_home_bp = Blueprint("admin_home", __name__, url_prefix="/admin")


def _feedback_counts():
    """(未確認のお問い合わせ件数, アンケートの送信件数)。表が無い等で読めなければ (None, None)。"""
    try:
        new_inquiries = (
            db.session.query(db.func.count(FeedbackSubmission.id))
            .filter(FeedbackSubmission.status == STATUS_NEW, FeedbackSubmission.inquiry_category.isnot(None))
            .scalar()
        )
        surveys = (
            db.session.query(db.func.count(FeedbackSubmission.id))
            .filter(FeedbackSubmission.survey_answered.is_(True))
            .scalar()
        )
        return new_inquiries, surveys
    except SQLAlchemyError:
        db.session.rollback()
        return None, None


def _ops_open_count():
    """運営管理：未解消の警告の件数。表がまだ無い等で読めなければ None。"""
    try:
        from ops.models import OpsAlert
        return db.session.query(db.func.count(OpsAlert.id)).filter(OpsAlert.status == "open").scalar()
    except SQLAlchemyError:
        db.session.rollback()
        return None


@admin_home_bp.route("/home")
@admin_required
def home():
    new_inquiries, surveys = _feedback_counts()
    return render_template(
        "admin/home.html",
        admin=current_admin(),
        new_inquiries=new_inquiries,
        survey_count=surveys,
        announcement_count=count_published(),
        ops_open=_ops_open_count(),
    )
