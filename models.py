"""
models.py
------------------------------------------------------------
ユーザー関連のDBモデル。今回はメール＋パスワード認証のみ実装するが、
将来Googleログインを追加しても同じUserテーブルへ統合できるよう、
auth_provider / provider_user_id を最初から持たせている。
"""

from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    email = db.Column(db.String(255), unique=True, nullable=False, index=True)

    # Googleログイン等、パスワードを持たない認証方式にも将来対応できるよう
    # nullable にしている（今回のメール認証では必ず値が入る）。
    password_hash = db.Column(db.String(255), nullable=True)

    # "email"（今回実装する方式）| 将来 "google" 等を追加する想定
    auth_provider = db.Column(db.String(20), nullable=False, default="email")

    # Google等の外部IDプロバイダ側のユーザーID。今回は使わないため空でよい。
    provider_user_id = db.Column(db.String(255), nullable=True)

    # 初回ログイン後の「ルナの案内所」を見たかどうか
    onboarding_completed = db.Column(db.Boolean, nullable=False, default=False)

    # 規約・プライバシーポリシーへの同意状態。
    # onboarding_completed とは別に持たせることで、
    # 「案内は見た/見ていない」と「今のバージョンの規約に同意した/していない」を
    # 別々に判定できるようにしている（将来バージョンが変わったときの再同意用）。
    terms_agreed_version = db.Column(db.String(20), nullable=True)
    terms_agreed_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # メールアドレスの持ち主だと確認できた日時（UTC）。
    # メール認証（仮登録→認証リンク）を経て作られた会員には、必ず値が入る。
    # この列を追加する前から登録している会員は、空（NULL）のまま。
    # （既存会員にメール確認をどう求めるかは未決定。今は空でも、これまでどおりログインできる）
    email_verified_at = db.Column(db.DateTime, nullable=True)

    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw_password)


class AdminUser(db.Model):
    """管理者アカウント。一般ユーザー（User）とは別のテーブル・別のログインで、
    互いに行き来できない。ルナに出す共通の画像（人物・服）を登録する人だけが使う。"""

    __tablename__ = "admin_users"

    id = db.Column(db.Integer, primary_key=True)

    # ログイン名（メールアドレスである必要はない）
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)

    # パスワードはハッシュ化して保存する（平文は持たない・コードにも書かない）
    password_hash = db.Column(db.String(255), nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)
