"""
feedback_notify.py
------------------------------------------------------------
お問い合わせ・アンケートが届いたときの、管理者へのメール通知。

・メールの送信方式は SMTP（Gmailなど）。Pythonの標準機能（smtplib）だけを使う。
・送信用の認証情報は、環境変数だけで管理する（コード・HTML・JS・DB・GitHubには置かない）：
    MAIL_USERNAME   送信に使うアカウント（例：Gmailのアドレス）   必須
    MAIL_PASSWORD   Gmailの「アプリパスワード」                    必須
    MAIL_SERVER     省略時 smtp.gmail.com
    MAIL_PORT       省略時 587（STARTTLS）
    MAIL_FROM       省略時 MAIL_USERNAME と同じ
    APP_BASE_URL    省略可。メール内の管理画面リンクの先頭（例：https://xxxx.onrender.com）
・通知先アドレスと ON/OFF は DB（feedback_notify_settings）に保存する。
・メールの送信に失敗しても、利用者の送信は保存済みで、画面は成功のまま。
  失敗は、サーバーのログと、通知設定画面（直近の送信失敗）に残す。
  ログにも画面にも、パスワードなどの認証情報は出さない。
・メールには、利用者の画像・パスワード・メールアドレス・お問い合わせ本文は入れない。
  （詳しい内容は、管理画面で確認する）
"""

import logging
import os
import re
import smtplib
import threading
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import current_app, url_for

from extensions import db
from feedback_models import CATEGORY_LABELS, FeedbackNotifySetting

logger = logging.getLogger("mirror.feedback_notify")

# 通知先として受け付ける形（改行などを含む値は通さない）
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
MAX_EMAIL = 255
SMTP_TIMEOUT = 10  # 秒

SUBJECT_INQUIRY = "【ミラー】新しいお問い合わせ"
SUBJECT_SURVEY = "【ミラー】新しいアンケート回答"


# ------------------------------------------------------------
# 設定の読み書き
# ------------------------------------------------------------

def get_settings():
    """保存済みの設定の行。まだ無ければ None（初期値は呼び出し側の defaults を使う）。"""
    return FeedbackNotifySetting.query.first()


def settings_view():
    """画面・通知判定で使う設定（行が無いときは初期値：問い合わせON・アンケートのみOFF）。"""
    row = get_settings()
    if row is None:
        return {"email": "", "inquiry": True, "survey_only": False, "last_error": None, "last_error_at": None}
    return {
        "email": row.notify_email or "",
        "inquiry": bool(row.notify_inquiry),
        "survey_only": bool(row.notify_survey_only),
        "last_error": row.last_error,
        "last_error_at": row.last_error_at,
    }


def validate_email(value):
    """通知先の入力チェック。問題があれば、画面に出す文言を返す（OKなら None）。空は「通知先なし」として許可。"""
    if not value:
        return None
    if len(value) > MAX_EMAIL:
        return "メールアドレスが長すぎます。"
    if not EMAIL_RE.match(value):
        return "メールアドレスの形式が正しくありません。"
    return None


def save_settings(email, notify_inquiry, notify_survey_only):
    row = get_settings()
    if row is None:
        row = FeedbackNotifySetting()
        db.session.add(row)
    row.notify_email = email or None
    row.notify_inquiry = bool(notify_inquiry)
    row.notify_survey_only = bool(notify_survey_only)
    db.session.commit()


def _record_result(error_text):
    """直近の送信結果を残す（成功なら失敗表示を消す）。設定の行が無ければ何もしない。"""
    row = get_settings()
    if row is None:
        return
    row.last_error = (error_text or None) and error_text[:300]
    row.last_error_at = datetime.utcnow() if error_text else None
    db.session.commit()


# ------------------------------------------------------------
# メール送信
# ------------------------------------------------------------

def mail_config():
    """環境変数からの送信設定。MAIL_USERNAME / MAIL_PASSWORD が無ければ None。"""
    username = os.environ.get("MAIL_USERNAME", "").strip()
    password = os.environ.get("MAIL_PASSWORD", "")
    if not username or not password:
        return None
    try:
        port = int(os.environ.get("MAIL_PORT", "587"))
    except ValueError:
        port = 587
    return {
        "server": os.environ.get("MAIL_SERVER", "smtp.gmail.com").strip() or "smtp.gmail.com",
        "port": port,
        "username": username,
        "password": password,
        "from": os.environ.get("MAIL_FROM", "").strip() or username,
    }


def mail_configured():
    return mail_config() is not None


def send_mail(to_address, subject, body):
    """1通送る。成功なら None、失敗なら「短い失敗理由（認証情報を含まない）」を返す。例外は外に出さない。"""
    cfg = mail_config()
    if cfg is None:
        return "メール送信の設定（環境変数 MAIL_USERNAME / MAIL_PASSWORD）がありません。"

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = cfg["from"]
    message["To"] = to_address
    message.set_content(body)

    try:
        if cfg["port"] == 465:
            with smtplib.SMTP_SSL(cfg["server"], cfg["port"], timeout=SMTP_TIMEOUT) as smtp:
                smtp.login(cfg["username"], cfg["password"])
                smtp.send_message(message)
        else:
            with smtplib.SMTP(cfg["server"], cfg["port"], timeout=SMTP_TIMEOUT) as smtp:
                smtp.starttls()
                smtp.login(cfg["username"], cfg["password"])
                smtp.send_message(message)
        return None
    except smtplib.SMTPAuthenticationError:
        return "メールサーバーへのログインに失敗しました（ユーザー名またはアプリパスワードを確認してください）。"
    except Exception as e:  # noqa: BLE001 通知の失敗で本体を止めないため、何が起きても握りつぶして理由だけ返す
        # 例外の型名だけを残す（本文には認証情報が入りうるため、詳しい文面は出さない）
        return "メールを送れませんでした（%s）。" % type(e).__name__


# ------------------------------------------------------------
# 通知メールの内容と、送るかどうかの判定
# ------------------------------------------------------------

def _admin_link():
    base = os.environ.get("APP_BASE_URL", "").strip().rstrip("/")
    if base:
        return base + url_for("feedback_admin.index")
    return url_for("feedback_admin.index", _external=True)


def build_notification(submission):
    """(件名, 本文)。個人情報・お問い合わせ本文・画像は入れない。"""
    from feedback import BUG, QUESTION_BY_NO  # 循環importを避けるため、使う時に読み込む

    is_inquiry = submission.inquiry_category is not None
    when = (submission.created_at or datetime.utcnow()) + timedelta(hours=9)  # 日本時間
    category = CATEGORY_LABELS.get(submission.inquiry_category, "") if is_inquiry else "（アンケートのみ）"
    bug_items = [
        QUESTION_BY_NO[a.question_no]["short"]
        for a in submission.answers
        if a.choice_key == BUG and a.question_no in QUESTION_BY_NO
    ]

    lines = [
        "ミラーに新しい%sが届きました。" % ("お問い合わせ" if is_inquiry else "アンケート回答"),
        "",
        "受付日時：%s（日本時間）" % when.strftime("%Y-%m-%d %H:%M"),
        "お問い合わせの種類：%s" % category,
        "不具合が報告された項目：%s" % ("、".join(bug_items) if bug_items else "なし"),
        "",
        "詳しい内容は、管理画面で確認してください。",
        _admin_link(),
    ]
    return (SUBJECT_INQUIRY if is_inquiry else SUBJECT_SURVEY), "\n".join(lines)


def should_notify(submission, settings):
    """通知先があり、この種類の通知がONのときだけ True。"""
    if not settings["email"]:
        return False
    if submission.inquiry_category is not None:
        return settings["inquiry"]
    return settings["survey_only"]  # アンケートのみ


def _deliver(app, to_address, subject, body):
    with app.app_context():
        error = send_mail(to_address, subject, body)
        try:
            _record_result(error)
        except Exception:  # noqa: BLE001
            db.session.rollback()
        if error:
            logger.error("通知メールの送信に失敗しました: %s", error)


def _run_in_background(func, *args):
    """メール送信で利用者の画面を待たせないよう、別スレッドで実行する（テストでは差し替える）。"""
    threading.Thread(target=func, args=args, daemon=True).start()


def notify_new_submission(submission):
    """保存が終わった送信について、必要なら管理者へ通知する。何が起きても例外は出さない。"""
    try:
        settings = settings_view()
        if not should_notify(submission, settings):
            return
        subject, body = build_notification(submission)
        app = current_app._get_current_object()
        _run_in_background(_deliver, app, settings["email"], subject, body)
    except Exception:  # noqa: BLE001 通知の準備に失敗しても、利用者の送信は成功のまま
        db.session.rollback()
        logger.exception("通知メールの準備に失敗しました")
