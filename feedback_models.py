"""
feedback_models.py
------------------------------------------------------------
「アンケート付きお問い合わせフォーム」のDBモデル。

・既存の models.py（User / AdminUser）、shop_models.py は変更していない。
・テーブルは新規の2つだけ（feedback_submissions / feedback_answers）。既存テーブルには触れない。
  作成は migrations/versions/e7b3c9a41d28_add_feedback_tables.py（flask db upgrade）で行う。
・個人情報を不要に集めない：
    - メールアドレスはこちらにコピーしない。返信が必要なときは、会員（users）のメールを user_id で引く。
    - ユーザーの画像は一切受け取らない・保存しない。
・会員が退会などで users から消えても、集計が壊れないよう user_id は SET NULL。
"""

from datetime import datetime

from extensions import db

# 問い合わせの種類
CATEGORY_BUG = "bug"
CATEGORY_HOWTO = "howto"
CATEGORY_REQUEST = "request"
CATEGORY_OTHER = "other"
CATEGORY_LABELS = {
    CATEGORY_BUG: "不具合の報告",
    CATEGORY_HOWTO: "操作方法について",
    CATEGORY_REQUEST: "改善・機能の要望",
    CATEGORY_OTHER: "その他",
}

# 対応状況（管理者が見た/対応済みの印をつけられる）
STATUS_NEW = "new"
STATUS_READ = "read"
STATUS_DONE = "done"
STATUS_LABELS = {STATUS_NEW: "未確認", STATUS_READ: "確認済み", STATUS_DONE: "対応済み"}


class FeedbackSubmission(db.Model):
    """1回の送信（アンケートのみ / お問い合わせのみ / 両方）。"""

    __tablename__ = "feedback_submissions"

    id = db.Column(db.Integer, primary_key=True)

    # 送った会員。会員が消えても、送信内容は残す（集計のため）
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # アンケートに1問以上答えたか。「過去に回答済み」の判定にも使う
    survey_answered = db.Column(db.Boolean, nullable=False, default=False)
    # 質問を将来変えたとき、どの版への回答か分かるように
    survey_version = db.Column(db.String(10), nullable=True)

    # お問い合わせ部分（アンケートのみの送信のときは空）
    inquiry_category = db.Column(db.String(20), nullable=True)
    inquiry_body = db.Column(db.Text, nullable=True)
    # 返信が必要か。True のときだけ、管理画面に会員のメールアドレスを表示する
    reply_wanted = db.Column(db.Boolean, nullable=False, default=False)

    status = db.Column(db.String(10), nullable=False, default=STATUS_NEW, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    user = db.relationship("User", lazy="joined")
    answers = db.relationship(
        "FeedbackAnswer",
        back_populates="submission",
        cascade="all, delete-orphan",
        order_by="FeedbackAnswer.question_no",
    )


class FeedbackAnswer(db.Model):
    """アンケートの1問ぶんの回答。項目ごとの集計がしやすいよう、1問1行にしている。"""

    __tablename__ = "feedback_answers"
    __table_args__ = (
        db.UniqueConstraint("submission_id", "question_no", name="uq_feedback_answers_submission_question"),
    )

    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(
        db.Integer,
        db.ForeignKey("feedback_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submission = db.relationship("FeedbackSubmission", back_populates="answers")

    question_no = db.Column(db.Integer, nullable=False, index=True)  # 1〜8
    choice_key = db.Column(db.String(20), nullable=False)  # 選んだ選択肢（例: good / bug / unused）
    # 「不具合があった」を選んだときだけ入る詳しい内容
    detail = db.Column(db.Text, nullable=True)


class FeedbackNotifySetting(db.Model):
    """管理者へのメール通知の設定（1行だけ使う）。

    ・メールを送るための認証情報（Gmailのアプリパスワード等）は、ここには置かない。
      環境変数（MAIL_USERNAME / MAIL_PASSWORD など）だけで管理する。
    ・通知先メールアドレスと、通知のON/OFFだけを持つ。
    ・last_error は、直近の送信失敗の短い説明（認証情報は含めない）。管理画面に表示する。
    """

    __tablename__ = "feedback_notify_settings"

    id = db.Column(db.Integer, primary_key=True)
    notify_email = db.Column(db.String(255), nullable=True)
    # お問い合わせが届いたときに通知する（初期：ON）
    notify_inquiry = db.Column(db.Boolean, nullable=False, default=True)
    # アンケートのみが届いたときに通知する（初期：OFF）
    notify_survey_only = db.Column(db.Boolean, nullable=False, default=False)
    last_error = db.Column(db.String(300), nullable=True)
    last_error_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
