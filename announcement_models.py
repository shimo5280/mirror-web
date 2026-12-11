"""
announcement_models.py
------------------------------------------------------------
「お知らせ」機能のDBモデル。

・既存の models.py（User / AdminUser）、shop_models.py、feedback_models.py は変更していない。
・テーブルは新規の2つだけ（announcements / announcement_reads）。既存テーブルには触れない。
  作成は migrations/versions/g2d9e3b60a47_add_announcement_tables.py（flask db upgrade）で行う。
・既読はユーザーごとに1行（announcement_reads）。「未読＝公開中で、自分の既読の行がないもの」。
  会員が消えたら、その人の既読の行も一緒に消える。お知らせを消したら、その既読の行も消える。
"""

from datetime import datetime

from extensions import db

TITLE_MAX = 100
BODY_MAX = 5000


class Announcement(db.Model):
    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(TITLE_MAX), nullable=False)
    body = db.Column(db.Text, nullable=False)

    # 公開中だけ、会員に見える。下書き・非公開は管理者だけが見られる
    is_published = db.Column(db.Boolean, nullable=False, default=False)
    # 最初に公開した日時（ユーザー画面の「投稿日」。非公開→公開し直しても変わらない）
    published_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    reads = db.relationship(
        "AnnouncementRead",
        backref="announcement",
        cascade="all, delete-orphan",
    )


class AnnouncementRead(db.Model):
    """「この会員が、このお知らせを開いた」という記録（会員ごと）。"""

    __tablename__ = "announcement_reads"
    __table_args__ = (
        db.UniqueConstraint("user_id", "announcement_id", name="uq_announcement_reads_user_announcement"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    announcement_id = db.Column(
        db.Integer,
        db.ForeignKey("announcements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    read_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
