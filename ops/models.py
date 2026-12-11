"""
ops/models.py ── 運営管理（ops）の表
------------------------------------------------------------
作成は migrations/versions/m1a7c5e16f39_add_ops_tables.py（flask db upgrade）で行う。
どれも「追加だけ」の表。既存の表（users など）には触れない。
個人情報（メールアドレス・パスワード・合言葉・画像・IPアドレス）は、どの表にも入れない。
"""

from datetime import datetime

from extensions import db


class OpsEvent(db.Model):
    """エラー・異常の1件ずつの記録（30日で自動削除）。"""

    __tablename__ = "ops_events"

    id = db.Column(db.Integer, primary_key=True)
    occurred_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    kind = db.Column(db.String(40), nullable=False, index=True)      # 異常の種類（ops/catalog.py）
    area = db.Column(db.String(80), nullable=False, default="")       # 機能・場所（画面の名前など）
    severity = db.Column(db.String(10), nullable=False)               # critical / warning / info
    error_type = db.Column(db.String(80), nullable=True)               # エラーの型名（例：OperationalError）
    message = db.Column(db.String(300), nullable=True)                 # 短い説明（個人情報・秘密を消したもの）
    alert_id = db.Column(db.Integer, nullable=True, index=True)        # まとめ先の警告（ops_alerts.id）


class OpsAlert(db.Model):
    """警告。同じ異常（種類＋場所）をまとめた1件。"""

    __tablename__ = "ops_alerts"

    id = db.Column(db.Integer, primary_key=True)
    fingerprint = db.Column(db.String(130), nullable=False, index=True)  # 種類＋場所（同じ異常の見分け）
    kind = db.Column(db.String(40), nullable=False)
    area = db.Column(db.String(80), nullable=False, default="")
    severity = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="open", index=True)  # open / resolved
    first_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    count = db.Column(db.Integer, nullable=False, default=0)
    last_error_type = db.Column(db.String(80), nullable=True)
    last_message = db.Column(db.String(300), nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)
    last_mail_at = db.Column(db.DateTime, nullable=True)   # 最後に警告メールを送ろうとした日時
    mail_count = db.Column(db.Integer, nullable=False, default=0)
    count_at_last_mail = db.Column(db.Integer, nullable=False, default=0)
    recovery_mailed = db.Column(db.Boolean, nullable=False, default=False)


class OpsMailLog(db.Model):
    """警告メールの送信記録（成功・失敗）。"""

    __tablename__ = "ops_mail_log"

    id = db.Column(db.Integer, primary_key=True)
    sent_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    alert_id = db.Column(db.Integer, nullable=True, index=True)
    mail_kind = db.Column(db.String(20), nullable=False)    # alert / reminder / recovery / test / cap
    severity = db.Column(db.String(10), nullable=True)
    status = db.Column(db.String(10), nullable=False)       # sent / failed / skipped
    detail = db.Column(db.String(300), nullable=True)       # 失敗の理由（認証情報なし）・送らなかった理由


class OpsSettings(db.Model):
    """運営管理の設定（1行だけ：id=1）。"""

    __tablename__ = "ops_settings"

    id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    alert_email = db.Column(db.String(255), nullable=True)      # 通知先（空なら、お問い合わせ通知の通知先を使う）
    error_threshold = db.Column(db.Integer, nullable=False, default=5)         # 通常のエラー：この件数で警告
    error_window_minutes = db.Column(db.Integer, nullable=False, default=10)   # 　〃　：この分数のうちに
    daily_mail_limit = db.Column(db.Integer, nullable=False, default=20)       # 通常の警告メールの1日の上限
    critical_daily_mail_limit = db.Column(db.Integer, nullable=False, default=50)  # 緊急の警告メールの1日の上限（別枠）
    resend_hours_warning = db.Column(db.Integer, nullable=False, default=6)    # 続いているときの再通知の間隔（警告）
    resend_hours_critical = db.Column(db.Integer, nullable=False, default=1)   # 　〃　（緊急）
    resolve_minutes = db.Column(db.Integer, nullable=False, default=30)        # この分数、新しい発生が無ければ「解消」
    updated_at = db.Column(db.DateTime, nullable=True)

    # ---- 運営管理②（容量・負荷）。変更31で追加 ----
    db_limit_mb = db.Column(db.Integer, nullable=True)            # データベースの契約上の容量上限（MB）。空なら使用率は出さない
    cloudinary_credit_limit = db.Column(db.Float, nullable=True)  # Cloudinary の月のクレジット上限（空なら API の値を使う）
    usage_warn_pct = db.Column(db.Integer, nullable=False, default=80)   # 容量・利用量：警告（%）
    usage_crit_pct = db.Column(db.Integer, nullable=False, default=95)   # 容量・利用量：緊急（%）
    mem_warn_pct = db.Column(db.Integer, nullable=False, default=85)     # メモリ：警告（%）
    mem_crit_pct = db.Column(db.Integer, nullable=False, default=95)     # メモリ：緊急（%）
    cpu_warn_pct = db.Column(db.Integer, nullable=False, default=85)     # CPU：警告（%・3回続けて）
    cpu_crit_pct = db.Column(db.Integer, nullable=False, default=95)     # CPU：緊急（%・3回続けて）
    resp_warn_ms = db.Column(db.Integer, nullable=False, default=2000)   # 応答時間（遅いほうから5%の値）：警告（ミリ秒）
    resp_crit_ms = db.Column(db.Integer, nullable=False, default=5000)   # 　〃　：緊急（ミリ秒）
    spike_factor = db.Column(db.Integer, nullable=False, default=5)      # アクセス急増：ふだん（7日間の中央値）の何倍で警告
    spike_min_requests = db.Column(db.Integer, nullable=False, default=300)  # アクセス急増：5分あたりこの件数未満は対象外
    # 運営管理③：週1回の運営状況報告メール
    weekly_report_enabled = db.Column(db.Boolean, nullable=False, default=False)  # 最初は「送らない」
    weekly_report_weekday = db.Column(db.Integer, nullable=False, default=0)      # 0＝月曜 … 6＝日曜
    weekly_report_hour = db.Column(db.Integer, nullable=False, default=9)         # 送信時刻（日本時間・時）


class OpsMetric(db.Model):
    """点検ごとの数値（容量・利用量・負荷）。
    負荷（source=server）は7日、容量（db・cloudinary）は30日を細かく残し、それより古いものは1日1件に間引き、400日で削除。"""

    __tablename__ = "ops_metrics"

    id = db.Column(db.Integer, primary_key=True)
    measured_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    source = db.Column(db.String(20), nullable=False)          # db / cloudinary / server
    key = db.Column(db.String(40), nullable=False, index=True)  # 例：db_bytes, cld_credits_pct, mem_pct
    value = db.Column(db.Float, nullable=True)


class OpsCheckState(db.Model):
    """点検の種類ごとの状態と、「点検中」の印（複数のサーバー・プロセスで点検が重ならないため）。"""

    __tablename__ = "ops_check_state"

    name = db.Column(db.String(30), primary_key=True)          # db / cloudinary / server
    last_started_at = db.Column(db.DateTime, nullable=True)
    last_finished_at = db.Column(db.DateTime, nullable=True)
    last_ok_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(12), nullable=False, default="never")  # ok / warning / critical / unavailable / error / never
    summary = db.Column(db.String(300), nullable=True)          # 画面に出す短い説明（日本語）
    consecutive_failures = db.Column(db.Integer, nullable=False, default=0)
    lock_until = db.Column(db.DateTime, nullable=True)


# ------------------------------------------------------------
# 運営管理③（会員数・利用状況）
# ------------------------------------------------------------
class MemberUsageDay(db.Model):
    """会員が「その日に使った」という記録（1人・1日・利用元・サービスごとに1行）。
    写真・操作内容・チャット本文などは持たない。13か月で削除し、そのあとは ops_stats の集計値だけが残る。
    完全退会した会員の行は、1時間ごとの集計のときに削除する。"""
    __tablename__ = "member_usage_days"

    day = db.Column(db.Date, primary_key=True)                       # 日本時間の日付
    user_id = db.Column(db.Integer, primary_key=True, index=True)    # 会員ID（users.id）
    client = db.Column(db.String(10), primary_key=True)              # web / app
    service = db.Column(db.String(20), primary_key=True, default="mirror")  # mirror（将来：nova / decora）
    first_at = db.Column(db.DateTime, nullable=False)                # その日の最初の利用（UTC）
    last_at = db.Column(db.DateTime, nullable=False, index=True)     # その日の最後の利用（UTC・2分ごとに更新）


class OpsStat(db.Model):
    """個人を含まない集計値（日別・月別）。会員が完全に削除されても残る。
    例：(day, 2026-12-06, signups, "", 3) ／ (month, 2026-12-01, active_users, "app", 120)
    将来の「有料会員数」「チケットの購入・消費」「NOVA・デコラの利用者数」も、項目名（key）と内訳（dim）を足すだけで入る。"""
    __tablename__ = "ops_stats"

    period = db.Column(db.String(10), primary_key=True)        # day / month
    start = db.Column(db.Date, primary_key=True)               # 期間の最初の日（日本時間）
    key = db.Column(db.String(40), primary_key=True)           # 項目名（ops/usage.py の STAT_LABELS）
    dim = db.Column(db.String(40), primary_key=True, default="")  # 内訳（"" ＝全体、web / app、mirror:web など）
    value = db.Column(db.Float, nullable=True)
