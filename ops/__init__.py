"""
ops/ ── 運営管理（Web版・スマートフォンアプリ版の両方の運営に使う共通基盤）
------------------------------------------------------------
運営管理①（守りの土台）：
  models.py    表（ops_events・ops_alerts・ops_mail_log・ops_settings）
  catalog.py   異常の種類と、警告メールの日本語の説明
  sanitize.py  記録・メールから個人情報や秘密を消す
  core.py      記録・警告のまとめ・警告メール・復旧の確認・古い記録の削除
  health.py    外部監視用の入口 /healthz
  views.py     運営管理の画面 /admin/ops（既存の管理者ログインで守る）
運営管理②（容量・負荷）：
  monitor.py   データベースの容量・Cloudinary の利用量・サーバーの負荷の点検（/healthz から時間が来たものだけ）

異常の拾い方（init_app で設定。既存の処理の動きは変えない）：
  ・画面や処理の、予期しないエラー（利用者に「エラー」画面が出るもの）
      → Flask の「エラーが起きた」という合図（got_request_exception）で記録
        データベースの接続エラーなら「データベースにつながらない（緊急）」
  ・各ファイルがすでにログに書いているエラー（メール送信の失敗など。名前が "mirror." で始まるログ）
      → ログの出口で拾う（既存のファイルは変えない）
  ・管理者ログインの連続失敗による停止・会員ログインの停止・会員データの矛盾
      → admin.py・auth.py・common/auth.py に、記録の呼び出しを1行ずつ足している（動きは変えない）
"""

import logging

from flask import got_request_exception, request
from sqlalchemy.exc import DBAPIError, OperationalError

from ops import core
from ops.core import record  # noqa: F401  ほかのファイルから ops.record(...) で使う

_LOGGER_AREAS = {
    "mirror.account": "会員管理（退会・パスワード再設定）",
    "mirror.registration": "新規登録・メール確認",
    "mirror.feedback_notify": "お問い合わせ通知",
}


class _OpsLogHandler(logging.Handler):
    """"mirror." で始まるログの ERROR 以上を、運営管理に記録する。"""

    def __init__(self, app):
        super().__init__(level=logging.ERROR)
        self.app = app

    def emit(self, rec):
        try:
            msg = rec.getMessage()
            if "メール" in msg and "送信に失敗" in msg:
                kind = "mail_failed"
            elif "APP_BASE_URL" in msg:
                kind = "config_missing"
            else:
                kind = "app_error"
            area = _LOGGER_AREAS.get(rec.name, rec.name)
            et = rec.exc_info[0].__name__ if rec.exc_info and rec.exc_info[0] else None
            try:
                from flask import has_app_context
                if has_app_context():
                    core.record(kind, area, et, msg)
                else:
                    with self.app.app_context():
                        core.record(kind, area, et, msg)
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            pass


def _on_exception(sender, exception, **extra):
    try:
        try:
            area = request.url_rule.rule if request.url_rule else (request.endpoint or "")
        except Exception:  # noqa: BLE001
            area = ""
        if isinstance(exception, OperationalError) or (
            isinstance(exception, DBAPIError) and getattr(exception, "connection_invalidated", False)
        ):
            core.record("db_unavailable", "画面の処理（%s）" % area, type(exception).__name__, str(exception))
        else:
            core.record("server_error", area, type(exception).__name__, str(exception))
    except Exception:  # noqa: BLE001
        pass


def init_app(app, csrf=None):
    from ops import monitor
    from ops.health import health_bp
    from ops.views import ops_admin_bp

    monitor.init_app(app)  # アクセス数・応答時間を数える（このプロセスの中だけ。画面の処理は重くしない）
    from ops import usage
    usage.init_app(app)    # 会員が使った日の記録（1人1日1行・更新は2分に1回まで）

    app.register_blueprint(health_bp)
    app.register_blueprint(ops_admin_bp)
    if csrf is not None:
        csrf.exempt(health_bp)
    got_request_exception.connect(_on_exception, app, weak=False)
    base = logging.getLogger("mirror")
    if not any(isinstance(h, _OpsLogHandler) for h in base.handlers):
        base.addHandler(_OpsLogHandler(app))
