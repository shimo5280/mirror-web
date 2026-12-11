"""
account_models.py
------------------------------------------------------------
退会の手続き中（30日の猶予）の記録。

・既存の users テーブルは変更しない。「退会した会員」を、この新しい表に1行持つだけ。
  この表に行がある会員は、ログインできず、30日以内なら、ログインの流れで「復活」できる。
  30日をすぎると、アカウントを完全に削除する（このときに、この行も消える）。
・作成は migrations/versions/h4a1c7e52d93_add_account_withdrawals_table.py（flask db upgrade）で行う。
"""

from datetime import datetime

from extensions import db


class AccountWithdrawal(db.Model):
    __tablename__ = "account_withdrawals"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    withdrawn_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
