"""
registration.py
------------------------------------------------------------
メールアドレスでの新規登録を「仮登録 → 認証リンク → 本登録」にするための処理。
画面（URL）は auth.py に置き、ここには中身の処理だけを置く。

流れ：
  1. 規約に同意（今までどおり）
  2. メールアドレスを入力
  3. 仮登録：pending_registrations に1行。users にはまだ入れない。パスワードはまだ受け取らない
  4. 認証リンクつきのメールを送る（お問い合わせ通知・パスワード再設定と同じ feedback_notify.send_mail）
  5. リンクを開く（＝メールアドレスの本人確認）→ その画面でパスワードを決めて「本登録する」
  6. users に会員を作る（email_verified_at に確認日時）。仮登録の行は消す
  7. ログイン画面へ

パスワードを「リンクを開いたあと」に決めてもらう理由：
  仮登録の段階でパスワードを受け取ると、第三者が同じメールアドレスで登録し直して、
  パスワードを自分のものに置きかえられてしまう（持ち主がリンクを押すと、第三者のパスワードの会員ができる）。
  メールを受け取れる本人だけがパスワードを決められるようにして、これを防ぐ。
  仮登録の表には、パスワードを一切保存しない。

守っていること：
・認証リンクは署名つき（SECRET_KEY）。書き換えると無効
・有効期限は24時間（VERIFY_MAX_AGE）。期限をすぎた仮登録は、掃除で削除する
・リンクは1回だけ：本登録で仮登録の行を消すので、同じリンクは2回使えない
  さらに、送り直すたびにリンクの合言葉（token_nonce）を作り直すので、古いメールのリンクも使えなくなる
・送りすぎ防止：同じ仮登録へは60秒に1回まで・24時間で5通まで（DBで数える）。
  さらに、同じ回線（IPアドレス）からは1時間に10回まで（サーバーのメモリで数える）
・リンクを開いただけでは本登録しない（パスワードを入れて、画面のボタンを押したときだけ本登録する）
・仮登録中に、同じメールアドレスでもう一度登録されても、期限内のリンクは消さない（送れる状態なら、
  新しいリンクを送る＝そのとき前のリンクは使えなくなる）。第三者が登録し直しても、
  届くのは持ち主のメールだけなので、乗っ取りにはつながらない
・メールの設定が無い環境（手元のパソコンなど）では、メールは送らず、認証リンクをサーバーのログ（ターミナル）
  にだけ出す。Render上で APP_BASE_URL が無いときは、リンクを作らない（パスワード再設定と同じ考え方）
"""

import hmac
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta

from flask import current_app, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

import feedback_notify
from extensions import db
from identity_models import PendingRegistration
from models import User

logger = logging.getLogger("mirror.registration")

VERIFY_SALT = "mirror-email-verify"
VERIFY_MAX_AGE = 24 * 60 * 60       # 認証リンクの有効期限（秒）＝24時間
PENDING_TTL = timedelta(hours=24)    # 仮登録を残しておく期間（リンクの期限と同じ）
RESEND_INTERVAL = timedelta(seconds=60)  # 同じ仮登録へ送る間隔（最短）
MAX_SENDS = 5                        # 1つの仮登録へ送れる回数（仮登録の期間＝24時間のあいだ）

MAIL_SUBJECT = "【ミラー】メールアドレスの確認"


# ------------------------------------------------------------
# 仮登録
# ------------------------------------------------------------
def _new_nonce():
    return secrets.token_hex(16)


def find_pending(email):
    return PendingRegistration.query.filter_by(email=email).first()


def is_expired(pending, now=None):
    return pending.expires_at <= (now or datetime.utcnow())


def save_pending(email, terms_version, terms_at):
    """仮登録を作る。パスワードは受け取らない（本人確認のあとに決めてもらう）。

    ・同じメールアドレスの仮登録が期限内にあれば、そのまま使う（中身も、リンクの合言葉も、期限も変えない）。
      第三者が登録し直しても、持ち主に届いているリンクは消えない。
    ・期限切れの仮登録があれば、新しく作り直す。
    """
    now = datetime.utcnow()
    pending = find_pending(email)
    if pending is not None and not is_expired(pending, now):
        return pending
    if pending is None:
        pending = PendingRegistration(email=email)
        db.session.add(pending)
    pending.password_hash = None  # パスワードは仮登録に保存しない
    pending.terms_agreed_version = terms_version
    pending.terms_agreed_at = terms_at
    pending.token_nonce = _new_nonce()
    pending.send_count = 0
    pending.last_sent_at = None
    pending.created_at = now
    pending.expires_at = now + PENDING_TTL
    db.session.commit()
    return pending


# ------------------------------------------------------------
# 認証リンク
# ------------------------------------------------------------
def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt=VERIFY_SALT)


def make_token(pending):
    return _serializer().dumps({"pid": pending.id, "n": pending.token_nonce})


def pending_from_token(token):
    """有効なリンクなら、その仮登録。期限切れ・書き換え・使用済み・古いリンクなら None。"""
    try:
        data = _serializer().loads(token, max_age=VERIFY_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    try:
        pending = db.session.get(PendingRegistration, int(data.get("pid")))
    except (TypeError, ValueError):
        return None
    if pending is None or is_expired(pending):
        return None
    if not hmac.compare_digest(str(data.get("n", "")), pending.token_nonce):
        return None  # 送り直す前の古いリンク
    return pending


def _verify_link(token):
    base = os.environ.get("APP_BASE_URL", "").strip().rstrip("/")
    path = url_for("auth.verify_email", token=token)
    if base:
        return base + path
    # Render上で APP_BASE_URL が無いときは、リンクを作らない（アクセス時のホスト名から作ると、
    # 細工したアクセスで、偽のアドレスのリンクをメールに入れられるおそれがあるため）
    if os.environ.get("RENDER"):
        logger.error("APP_BASE_URL が設定されていないため、メール確認のリンクを作れません。")
        return None
    return url_for("auth.verify_email", token=token, _external=True)


def _mail_body(link):
    hours = VERIFY_MAX_AGE // 3600
    return "\n".join([
        "ミラーへの新規登録のお申し込みを受け付けました。",
        "",
        "次のリンクを開き、パスワードを決めて「本登録する」を押すと、登録が完了します（%d時間のあいだ、1回だけ使えます）。" % hours,
        link,
        "",
        "このメールに心当たりがない場合は、何もせず、このメールを破棄してください。",
        "登録は行われず、お申し込みの情報は%d時間後に自動で削除されます。" % hours,
    ])


def _deliver(app, to_address, link):
    with app.app_context():
        if not feedback_notify.mail_configured():
            # 手元のパソコンなど、メールの設定が無い環境：画面には出さず、サーバーのログにだけ出す
            logger.warning("メールの設定が無いため送信しません。メール確認のリンク（開発用・このログだけに出ます）: %s", link)
            return
        error = feedback_notify.send_mail(to_address, MAIL_SUBJECT, _mail_body(link))
        if error:
            logger.error("メール確認のメールの送信に失敗しました: %s", error)


def can_send(pending, now=None):
    now = now or datetime.utcnow()
    if is_expired(pending, now):
        return False
    if pending.send_count >= MAX_SENDS:
        return False
    if pending.last_sent_at is not None and now - pending.last_sent_at < RESEND_INTERVAL:
        return False
    return True


def send_verification(pending):
    """認証メールを送る（送れる状態のときだけ）。送ったら True。

    送るたびに合言葉を作り直す（前に送ったリンクは使えなくなる）。
    """
    now = datetime.utcnow()
    if not can_send(pending, now):
        return False
    pending.token_nonce = _new_nonce()
    pending.last_sent_at = now
    pending.send_count = (pending.send_count or 0) + 1
    db.session.commit()
    link = _verify_link(make_token(pending))
    if not link:
        return False
    app = current_app._get_current_object()
    feedback_notify._run_in_background(_deliver, app, pending.email, link)
    return True


# ------------------------------------------------------------
# 本登録
# ------------------------------------------------------------
REGISTERED = "registered"            # 本登録した
ALREADY_REGISTERED = "already"       # その間に、同じメールアドレスの会員ができていた（作らない）
FAILED = "failed"


def complete(pending, password):
    """仮登録から会員を作る。パスワードは、本人確認のリンクを開いた画面で入力されたもの。
    仮登録の行は消す（同じリンクは2回使えない）。(結果, 会員) を返す。"""
    email = pending.email
    try:
        if User.query.filter_by(email=email).first() is not None:
            # 二重登録はしない。仮登録だけ消して、ログインへ案内する
            db.session.delete(pending)
            db.session.commit()
            return ALREADY_REGISTERED, None
        now = datetime.utcnow()
        user = User(
            email=email,
            auth_provider="email",
            terms_agreed_version=pending.terms_agreed_version,
            terms_agreed_at=pending.terms_agreed_at,
            email_verified_at=now,
        )
        user.set_password(password)  # ハッシュにして保存（平文は持たない）
        db.session.add(user)
        db.session.delete(pending)
        db.session.commit()
        return REGISTERED, user
    except IntegrityError:
        # ほぼ同時に、同じメールアドレスの会員ができた場合（users.email は一意）
        db.session.rollback()
        return ALREADY_REGISTERED, None
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("本登録に失敗しました")
        return FAILED, None


# ------------------------------------------------------------
# 期限切れの仮登録の掃除
# ------------------------------------------------------------
_last_sweep = 0.0
_SWEEP_EVERY = 60 * 60  # 1時間に1回まで（新規登録・ログインのついでに行う）
_sweep_lock = threading.Lock()


def sweep_expired_pending(force=False):
    """期限（24時間）をすぎた仮登録を削除する。何があっても例外は出さない。削除した数を返す。"""
    global _last_sweep
    with _sweep_lock:
        now = time.time()
        if not force and now - _last_sweep < _SWEEP_EVERY:
            return 0
        _last_sweep = now
    try:
        count = (
            PendingRegistration.query
            .filter(PendingRegistration.expires_at <= datetime.utcnow())
            .delete(synchronize_session=False)
        )
        db.session.commit()
        return count
    except SQLAlchemyError:
        db.session.rollback()
        return 0
