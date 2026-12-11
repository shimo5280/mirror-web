"""
identity_models.py
------------------------------------------------------------
共通アカウント（Web版・Android版・iOS版で同じ会員を使う）のための表。

  pending_registrations   メールアドレスでの「仮登録」。本人確認（認証リンク）が済むまでは
                          ここだけに置き、users には入れない。本登録したら、この行は消す。
  user_identities         ログイン方法の管理。Google・Apple の「固定の識別番号（sub）」を、
                          users.id（全アプリ共通の会員番号）に結びつける。

・既存の users テーブルはそのまま使う（users.id が全アプリ共通の会員番号）。
・メールアドレス＋パスワードのログインは、これまでどおり users.email / users.password_hash で行う。
  （この表には入れない。既存のログインの仕組みを変えないため）
・作成は migrations/versions/i5c3e9a71b24_add_common_account_tables.py（flask db upgrade）で行う。
"""

from datetime import datetime

from extensions import db


class PendingRegistration(db.Model):
    """メールアドレスでの仮登録。1つのメールアドレスにつき1行だけ。"""

    __tablename__ = "pending_registrations"

    id = db.Column(db.Integer, primary_key=True)

    # 小文字にそろえて保存する（users.email と同じ）
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)

    # 使わない（常に空）。パスワードは仮登録に保存せず、本人確認のリンクを開いたあとに決めてもらう
    # （第三者が仮登録中にパスワードを置きかえる乗っ取りを防ぐため）。
    # 列は、作成済みのデータベースと食いちがわないよう、残してある（j7d4f0b82c35 で空でもよい列に変更）
    password_hash = db.Column(db.String(255), nullable=True)

    # 登録の前に同意した規約のバージョンと日時（本登録のときに users へ移す）
    terms_agreed_version = db.Column(db.String(20), nullable=False)
    terms_agreed_at = db.Column(db.DateTime, nullable=False)

    # 認証リンクの合言葉（ランダム）。送り直すたびに作り直すので、古いリンクは使えなくなる
    token_nonce = db.Column(db.String(64), nullable=False)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    # この時刻をすぎた仮登録は、リンクが使えず、掃除で削除される
    expires_at = db.Column(db.DateTime, nullable=False)

    # 送りすぎ防止（サーバーを再起動しても数え直しにならないよう、DBに持つ）
    last_sent_at = db.Column(db.DateTime, nullable=True)
    send_count = db.Column(db.Integer, nullable=False, default=0)


class UserIdentity(db.Model):
    """ログイン方法（Google・Apple）と会員の結びつき。

    ・(provider, subject) は一意：同じGoogle・Appleの識別番号が、2人の会員に結びつくことはない。
    ・メールアドレスが同じというだけでは、ここに行を作らない（自動で統合しない）。
      行を作るのは「その会員本人だと確認できたあと」だけ（identity.py を参照）。
    """

    __tablename__ = "user_identities"
    __table_args__ = (
        db.UniqueConstraint("provider", "subject", name="uq_user_identities_provider_subject"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # "google" | "apple"（将来ほかの方式を足すときも、この列で区別する）
    provider = db.Column(db.String(20), nullable=False)

    # Google・Apple 側の固定の識別番号（IDトークンの sub）。メールアドレスではない
    subject = db.Column(db.String(255), nullable=False)

    # 結びつけたときに、Google・Apple から受け取ったメールアドレス（参考情報。ログインの判定には使わない）
    # Appleの「メールを非公開」の場合は、Appleの中継用アドレスになる
    email = db.Column(db.String(255), nullable=True)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime, nullable=True)
