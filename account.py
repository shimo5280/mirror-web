"""
account.py
------------------------------------------------------------
「パスワードの再設定」と「退会・復活」。ブループリントは1つ（/auth 配下に、新しいURLを足すだけ）。

  /auth/forgot-password            パスワードを忘れた人が、メールアドレスを入れる
  /auth/reset-password/<token>     メールのリンクから、新しいパスワードを決める
  /auth/change-password           ログイン中の会員が、パスワードを変える（今のパスワードの確認つき）
  /auth/withdraw                   ログイン中の会員が、退会する（パスワード確認つき）
  /auth/restore                    退会の手続き中（30日以内）の会員が、ログインのあとに「復活」する

・既存の auth.py（登録・ログイン・案内所）には、必要な最小限の差し込みだけをした。
  会員のモデル（users）は変えていない。新しいテーブルは account_withdrawals の1つだけ。
・パスワード再設定のリンクは、署名つきの1回限りのトークン：
    - 有効期限は1時間
    - トークンの中に「今のパスワードの目印」が入っていて、パスワードを変えると、
      同じリンクは使えなくなる（＝1回しか使えない）
    - 署名は SECRET_KEY で行う。リンクを書き換えると無効になる
・「そのメールアドレスが登録されているか」は、画面からは分からない（登録の有無にかかわらず同じ表示）。
・メールの送信は、お問い合わせ通知と同じ仕組み（feedback_notify.send_mail、環境変数 MAIL_*）を使う。
  メールの設定が無い環境（ローカルなど）では、メールは送らず、再設定リンクをサーバーの
  ログ（ターミナル）にだけ出す。画面には出さない。
・退会（30日の猶予つき）：
    - パスワードを確認したうえで、会員を「退会の手続き中」にする（account_withdrawals に1行）。
      この間は、ログインも、ほかの端末でのログイン状態も、使えなくなる。
    - 30日以内に、同じメールアドレスとパスワードでログインすると、復活の確認画面が出る。
    - 30日をすぎたアカウントは、ログイン・新規登録のときに、自動で完全に削除する
      （アカウント、お知らせの既読、Google・Appleとの連携を削除。お問い合わせ・アンケートは、会員との結びつきを外して残す）。
    - このブラウザの画像・クローゼット（IndexedDB）は、退会の完了画面のボタンで、
      その場で消せる。消さなければ、復活したときに、そのまま使える。
      サーバーには、ユーザーの画像は保存されていない。
"""

import hashlib
import logging
import os
import threading
import time
from datetime import datetime, timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import SQLAlchemyError

import feedback_notify
from account_models import AccountWithdrawal
from announcement_models import AnnouncementRead
from extensions import db
from common import member_ids, storage_owner, tokens
from feedback_models import FeedbackSubmission
from identity_models import UserIdentity
from models import User

logger = logging.getLogger("mirror.account")

account_bp = Blueprint("account", __name__, url_prefix="/auth")

RESET_SALT = "mirror-password-reset"
RESET_MAX_AGE = 60 * 60  # 1時間（秒）
MIN_PASSWORD = 8         # 新規登録（auth.py）と同じ
GRACE_DAYS = 30          # 退会してから、完全に削除するまでの猶予（この間は復活できる）
RESTORE_SESSION_KEY = "restore_user_id"
RESTORE_SESSION_AT = "restore_started_at"
RESTORE_WINDOW = 10 * 60  # 復活の確認画面を開いていられる時間（秒）。パスワード確認後だけ入れる

# 再設定メールの送りすぎを防ぐ（1時間あたり）。サーバーのプロセスごとの簡易な制限。
_LIMIT_WINDOW = 60 * 60
_LIMIT_PER_IP = 10
_LIMIT_PER_EMAIL = 3
_LIMIT_CHANGE = 5  # パスワード変更で「今のパスワード」を間違えられる回数（1時間あたり）
_attempts = {}
_attempts_lock = threading.Lock()


# ------------------------------------------------------------
# 退会の手続き中（猶予30日）の判定・削除
# ------------------------------------------------------------
def withdrawn_at(user_id):
    """退会の手続き中ならその日時（UTC）、そうでなければ None。表がまだ無い等で読めなければ None
    （＝今までどおり、ふつうの会員として扱い、サイトを止めない）。"""
    try:
        row = AccountWithdrawal.query.filter_by(user_id=user_id).first()
    except SQLAlchemyError:
        db.session.rollback()
        return None
    return row.withdrawn_at if row else None


def is_expired(withdrawn):
    return withdrawn is not None and datetime.utcnow() - withdrawn > timedelta(days=GRACE_DAYS)


def purge_user(user_id):
    """会員を完全に削除する。お知らせの既読は消し、お問い合わせ・アンケートは結びつきを外して残す。"""
    try:
        AnnouncementRead.query.filter_by(user_id=user_id).delete(synchronize_session=False)
        FeedbackSubmission.query.filter_by(user_id=user_id).update({"user_id": None}, synchronize_session=False)
        AccountWithdrawal.query.filter_by(user_id=user_id).delete(synchronize_session=False)
        # Google・Appleとの連携（ログイン方法）も消す。消さないと、同じGoogle・Appleで新しく登録し直せないため
        UserIdentity.query.filter_by(user_id=user_id).delete(synchronize_session=False)
        # アプリのログイン用の合言葉（トークン）も消す
        tokens.revoke_all(user_id, commit=False)
        user = db.session.get(User, user_id)
        if user is not None:
            # この会員IDは「使い終わった番号」として記録し、別の会員に二度と使わない（common/member_ids.py）
            member_ids.retire(user_id)
            db.session.delete(user)
        db.session.commit()
        return True
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("期限切れの退会アカウントの削除に失敗しました")
        return False


def purge_if_expired(user_id):
    """退会から30日をすぎていれば、完全に削除して True。それ以外は False。"""
    if is_expired(withdrawn_at(user_id)):
        return purge_user(user_id)
    return False


_last_sweep = 0.0
_SWEEP_EVERY = 60 * 60  # 期限切れの一括削除は、1時間に1回まで（ログイン・新規登録のついでに行う）
_sweep_lock = threading.Lock()


def sweep_expired():
    """期限（30日）をすぎた退会アカウントを、まとめて完全に削除する。何があっても例外は出さない。"""
    global _last_sweep
    with _sweep_lock:
        now = time.time()
        if now - _last_sweep < _SWEEP_EVERY:
            return
        _last_sweep = now
    try:
        cutoff = datetime.utcnow() - timedelta(days=GRACE_DAYS)
        ids = [r.user_id for r in AccountWithdrawal.query.filter(AccountWithdrawal.withdrawn_at < cutoff).limit(200).all()]
    except SQLAlchemyError:
        db.session.rollback()
        return
    for uid in ids:
        purge_user(uid)


def email_conflict_message(email):
    """新規登録のメールアドレスが、すでに使われているときの文言（使えるなら None）。
    退会から30日をすぎた古いアカウントは、ここで完全に削除して、使えるようにする。"""
    existing = User.query.filter_by(email=email).first()
    if existing is None:
        return None
    if purge_if_expired(existing.id):
        return None
    if withdrawn_at(existing.id) is not None:
        return "このメールアドレスは、退会の手続き中です。ログインすると、退会から30日以内なら復活できます。"
    return "このメールアドレスはすでに登録されています。"


def start_restore_if_withdrawn(user):
    """ログインしようとした会員（パスワード確認ずみ）が退会の手続き中なら、復活の確認画面へ進める。
    ふつうの会員なら None（auth.py は、これまでどおりログインさせる）。"""
    withdrawn = withdrawn_at(user.id)
    if withdrawn is None:
        return None
    if is_expired(withdrawn):
        purge_user(user.id)
        flash("メールアドレスまたはパスワードが違います。")
        return redirect(url_for("auth.login"))
    session[RESTORE_SESSION_KEY] = user.id
    session[RESTORE_SESSION_AT] = time.time()
    return redirect(url_for("account.restore"))


# ------------------------------------------------------------
# トークン
# ------------------------------------------------------------
def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt=RESET_SALT)


def _fingerprint(user):
    """今のパスワードの目印（パスワードそのものではない）。変えると、古いリンクが使えなくなる。"""
    return hashlib.sha256((user.password_hash or "").encode("utf-8")).hexdigest()[:16]


def make_reset_token(user):
    return _serializer().dumps({"uid": user.id, "ph": _fingerprint(user)})


def user_from_reset_token(token):
    """有効なトークンなら、その会員。期限切れ・改ざん・使用済み（パスワード変更済み）なら None。"""
    try:
        data = _serializer().loads(token, max_age=RESET_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    user = db.session.get(User, data.get("uid"))
    # 退会の手続き中（30日以内）の会員も、パスワードを再設定できる（そのあとログインして、復活を選べる）。
    # 30日をすぎて削除される予定のアカウントは、対象外。
    if user is None or not user.password_hash or is_expired(withdrawn_at(user.id)):
        return None
    if data.get("ph") != _fingerprint(user):
        return None
    return user


# ------------------------------------------------------------
# 送りすぎの制限
# ------------------------------------------------------------
def _too_many(key, limit):
    """key の試行を1回数え、1時間のうちに limit を超えていれば True。"""
    now = time.time()
    with _attempts_lock:
        stamps = [t for t in _attempts.get(key, []) if now - t < _LIMIT_WINDOW]
        stamps.append(now)
        _attempts[key] = stamps
        if len(_attempts) > 5000:  # 溜まりすぎないよう、古いものを掃除する
            for k in [k for k, v in _attempts.items() if not v or now - v[-1] >= _LIMIT_WINDOW]:
                _attempts.pop(k, None)
        return len(stamps) > limit


# ------------------------------------------------------------
# パスワードの再設定
# ------------------------------------------------------------
def _reset_link(token):
    base = os.environ.get("APP_BASE_URL", "").strip().rstrip("/")
    path = url_for("account.reset_password", token=token)
    if base:
        return base + path
    # Render上でAPP_BASE_URLが未設定のときは、リンクを作らない（作らないので、メールも送られない）。
    # リンクの先頭を、アクセス時のホスト名から作ってしまうと、細工したアクセスで
    # 偽のアドレスのリンクをメールに入れられるおそれがあるため。
    # 手元のパソコンでは、これまでどおりホスト名から作る。
    if os.environ.get("RENDER"):
        logger.error("APP_BASE_URL が設定されていないため、パスワード再設定のリンクを作れません。")
        return None
    return url_for("account.reset_password", token=token, _external=True)


def _deliver_reset(app, to_address, link):
    with app.app_context():
        if not feedback_notify.mail_configured():
            # ローカルなど、メールの設定が無い環境：画面には出さず、サーバーのログにだけ出す
            logger.warning("メールの設定が無いため送信しません。再設定リンク（開発用・このログだけに出ます）: %s", link)
            return
        body = "\n".join([
            "ミラーのパスワード再設定のご依頼を受け付けました。",
            "",
            "次のリンクから、新しいパスワードを決めてください（1時間のあいだ、1回だけ使えます）。",
            link,
            "",
            "このメールに心当たりがない場合は、何もせず、このメールを破棄してください。",
            "パスワードは変わりません。",
        ])
        error = feedback_notify.send_mail(to_address, "【ミラー】パスワードの再設定", body)
        if error:
            logger.error("パスワード再設定メールの送信に失敗しました: %s", error)


@account_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        ip = request.remote_addr or "unknown"
        blocked = _too_many("ip:" + ip, _LIMIT_PER_IP) or (email and _too_many("mail:" + email, _LIMIT_PER_EMAIL))
        if not blocked and feedback_notify.EMAIL_RE.match(email):
            user = User.query.filter_by(email=email).first()
            if user is not None and user.password_hash and not is_expired(withdrawn_at(user.id)):
                link = _reset_link(make_reset_token(user))
                if link:  # リンクを作れなかったとき（Renderで APP_BASE_URL 未設定）は、送らない
                    app = current_app._get_current_object()
                    feedback_notify._run_in_background(_deliver_reset, app, user.email, link)
        # 登録の有無・制限にかかわらず、同じ表示にする（メールアドレスの存在を悟られないため）
        return render_template("auth/forgot_password.html", sent=True)

    return render_template("auth/forgot_password.html", sent=False)


@account_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = user_from_reset_token(token)
    if user is None:
        return render_template("auth/reset_password.html", invalid=True), 400

    if request.method == "POST":
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if len(password) < MIN_PASSWORD:
            flash("パスワードは8文字以上にしてください。")
            return redirect(url_for("account.reset_password", token=token))
        if password != password_confirm:
            flash("パスワードが一致しません。")
            return redirect(url_for("account.reset_password", token=token))
        try:
            user.set_password(password)
            # パスワードを変えたら、アプリのログイン（合言葉）はすべて無効にする（ログインし直してもらう）
            tokens.revoke_all(user.id, commit=False)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("パスワードを変更できませんでした。もう一度お試しください。")
            return redirect(url_for("account.reset_password", token=token))
        if withdrawn_at(user.id) is not None:
            flash("パスワードを変更しました。新しいパスワードでログインすると、アカウントを復活するかどうかを選べます。")
        else:
            flash("パスワードを変更しました。新しいパスワードでログインしてください。")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", invalid=False, token=token)


# ------------------------------------------------------------
# ログイン中のパスワード変更
# ------------------------------------------------------------
@account_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    # パスワードを持たない会員（将来の外部ログインなど）は、この画面の対象外
    if not current_user.password_hash:
        return redirect(url_for("auth.onboarding"))

    if request.method == "POST":
        # 他人が置きっぱなしの端末で、今のパスワードを当てずっぽうで試されるのを防ぐ
        if _too_many("chg:%s" % current_user.id, _LIMIT_CHANGE):
            flash("試行回数が多すぎます。しばらくしてから、もう一度お試しください。")
            return redirect(url_for("account.change_password"))
        current = request.form.get("current_password", "")
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if not current_user.check_password(current):
            flash("今のパスワードが違います。")
            return redirect(url_for("account.change_password"))
        if len(password) < MIN_PASSWORD:
            flash("新しいパスワードは8文字以上にしてください。")
            return redirect(url_for("account.change_password"))
        if password != password_confirm:
            flash("新しいパスワードが一致しません。")
            return redirect(url_for("account.change_password"))
        if password == current:
            flash("今のパスワードとは違うものにしてください。")
            return redirect(url_for("account.change_password"))
        try:
            current_user.set_password(password)  # ハッシュで保存する。元のパスワードは保存しない
            # パスワードを変えたら、アプリのログイン（合言葉）はすべて無効にする
            tokens.revoke_all(current_user.id, commit=False)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("パスワード変更に失敗しました")
            flash("パスワードを変更できませんでした。もう一度お試しください。")
            return redirect(url_for("account.change_password"))
        # ログイン状態は、この端末も、ほかの端末も、そのまま維持する
        return render_template("auth/change_password.html", done=True)

    return render_template("auth/change_password.html", done=False)


# ------------------------------------------------------------
# 退会（30日の猶予つき）と、復活
# ------------------------------------------------------------
@account_bp.route("/withdraw", methods=["GET", "POST"])
@login_required
def withdraw():
    if request.method == "POST":
        if request.form.get("confirm") != "on":
            flash("退会する場合は、確認のチェックを入れてください。")
            return redirect(url_for("account.withdraw"))
        if current_user.password_hash and not current_user.check_password(request.form.get("password", "")):
            flash("パスワードが違います。")
            return redirect(url_for("account.withdraw"))

        user_id = current_user.id
        # 端末内ストレージの持ち主の印（会員ID＋保存領域ID。common/storage_owner.py）。
        # 退会の完了画面の「この端末の画像を、今すぐ削除する」で、この会員の分だけを消すのに使う
        owner_key = storage_owner.owner_key(user_id)
        try:
            row = AccountWithdrawal.query.filter_by(user_id=user_id).first()
            if row is None:
                db.session.add(AccountWithdrawal(user_id=user_id, withdrawn_at=datetime.utcnow()))
            # 退会したら、アプリのログイン（合言葉）もすべて無効にする（復活したらログインし直す）
            tokens.revoke_all(user_id, commit=False)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("退会の処理に失敗しました")
            flash("退会の手続きができませんでした。もう一度お試しください。")
            return redirect(url_for("account.withdraw"))

        logout_user()
        session.clear()
        return render_template("auth/withdrawn.html", owner_key=owner_key, grace_days=GRACE_DAYS)

    return render_template("auth/withdraw.html", grace_days=GRACE_DAYS)


def _restore_candidate():
    """復活の確認画面を開いてよい会員（ログインのパスワード確認から10分以内・猶予期間内）。無ければ None。"""
    uid = session.get(RESTORE_SESSION_KEY)
    started = session.get(RESTORE_SESSION_AT)
    if not uid or not started or time.time() - float(started) > RESTORE_WINDOW:
        return None
    withdrawn = withdrawn_at(uid)
    if withdrawn is None or is_expired(withdrawn):
        return None
    return db.session.get(User, uid)


@account_bp.route("/restore", methods=["GET", "POST"])
def restore():
    user = _restore_candidate()
    if user is None:
        session.pop(RESTORE_SESSION_KEY, None)
        session.pop(RESTORE_SESSION_AT, None)
        flash("復活の手続きの有効時間が切れました。もう一度ログインしてください。")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        session.pop(RESTORE_SESSION_KEY, None)
        session.pop(RESTORE_SESSION_AT, None)
        if request.form.get("action") != "restore":
            flash("復活しませんでした。")
            return redirect(url_for("auth.login"))
        try:
            AccountWithdrawal.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("復活の手続きができませんでした。もう一度お試しください。")
            return redirect(url_for("auth.login"))
        login_user(user)
        from auth import has_current_consent  # 循環importを避けるため、使う時に読み込む

        if not user.onboarding_completed or not has_current_consent(user):
            return redirect(url_for("auth.onboarding"))
        return redirect(url_for("smartphone"))

    days_left = max(0, GRACE_DAYS - (datetime.utcnow() - withdrawn_at(user.id)).days)
    return render_template("auth/restore.html", days_left=days_left)
