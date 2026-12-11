"""
common/models.py ── 共通基盤の表
------------------------------------------------------------
作成は migrations/versions/k8e5a3c94d17_add_common_auth_tables.py（flask db upgrade）で行う。
どちらも「追加だけ」の表で、既存の表（users など）の中身は変えない。
"""

from datetime import datetime

from extensions import db


class ApiToken(db.Model):
    """アプリ版（Android・iOS）のログイン用の合言葉（トークン）。端末ごとに1行。

    ・合言葉そのものは保存しない。SHA-256 のハッシュだけを保存する（漏れても合言葉は分からない）
    ・どの会員の合言葉かは、この表の user_id だけで決まる（アプリから送られた会員IDは使わない）
    """

    __tablename__ = "api_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    # どの端末か（アプリから受け取った名前。表示用。例："iPhone 15"）
    device_name = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime, nullable=True)
    # この時刻をすぎた合言葉は使えない（使うたびに延長する）
    expires_at = db.Column(db.DateTime, nullable=False)


class RetiredMemberId(db.Model):
    """使い終わった会員ID（完全削除された会員の users.id）。

    この表にある番号は、新しい会員に二度と使わない（common/member_ids.py）。
    本番の PostgreSQL はもともと番号を再利用しないが、手元の SQLite では、いちばん大きい番号の会員を
    削除すると、その番号が次の会員に使われることがあるため、どの環境でも同じになるよう記録する。
    """

    __tablename__ = "retired_member_ids"

    user_id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    retired_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class StorageScope(db.Model):
    """このデータベースの「保存領域ID」（1行だけ）。

    端末内のストレージ（IndexedDB）の持ち主の印に入れて、環境（データベース）ごとに保存データを分ける。
    ・データベースを新しく作り直すと、別の保存領域IDになる（前のデータベースの会員の画像は見えない）
    ・データベースを中身ごと引っ越す（バックアップから戻す等）と、同じ保存領域IDのまま（画像はそのまま使える）
    ランダムな番号で、会員の情報は含まない。
    """

    __tablename__ = "storage_scopes"

    id = db.Column(db.Integer, primary_key=True, autoincrement=False)  # いつも 1
    scope_id = db.Column(db.String(32), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
