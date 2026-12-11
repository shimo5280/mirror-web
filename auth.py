"""
auth.py
------------------------------------------------------------
新規登録・ログイン・ログアウト・初回ログイン時の「ルナの案内所」を
まとめた認証用Blueprint。ミラー本体（app.py）との接続点は最小限にし、
将来、完成版のミラーへこのファイル一式をそのまま移植しやすいように
している。

守っていること：
・パスワードは平文で保持・表示しない（werkzeugでハッシュ化）
・エラーメッセージから「メールアドレスが存在するかどうか」を
  第三者に悟られないよう、ログイン失敗は常に同じ文言にする
・next パラメータは、サイト内の相対URLだけを許可する
  （外部サイトへの自由なリダイレクトを防ぐ）
・ログインに続けて失敗したら、そのメールアドレスでのログインを一定時間止める
  （パスワードを機械的に試され続けるのを防ぐ）
"""

import re
import threading
import time
from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

import account
import identity
import registration
from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# 現行の規約バージョン。将来、規約内容を変えたらこの値を上げるだけで、
# 既に同意済みのユーザーにも自動的に再同意画面が出るようになる
# （terms_agreed_version がこの値と一致しない限り「未同意」扱いになるため）。
CURRENT_TERMS_VERSION = "2.0"   # 2026年12月11日 改定（第2.0版）


# ---- ログイン試行の制限 ------------------------------------------------------
# 同じメールアドレスで、LOGIN_WINDOW_SEC 秒のうちに LOGIN_MAX_FAILS 回まちがえたら、
# その時点から LOGIN_LOCK_SEC 秒間、そのメールアドレスでのログインを受け付けない。
# ・メールアドレスが登録されているかどうかに関係なく、同じ数え方をする（存在を悟らせない）
# ・ロック中は、正しいパスワードでも入れない（総当たりを意味のないものにするため）
# ・記録はサーバーのメモリ内だけ（再起動で消える。DBは使わない）
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_SEC = 15 * 60
LOGIN_LOCK_SEC = 15 * 60
_LOGIN_TRACK_MAX = 5000  # 記録するメールアドレスの上限（メモリを際限なく使わないため）

_login_fails = {}  # email -> {"times": [失敗した時刻...], "locked_until": 時刻}
_login_lock = threading.Lock()


def _login_prune(now):
    """古い記録を捨てる。呼ぶときは _login_lock を持っていること。"""
    for key in list(_login_fails):
        rec = _login_fails[key]
        rec["times"] = [t for t in rec["times"] if now - t < LOGIN_WINDOW_SEC]
        if not rec["times"] and rec["locked_until"] <= now:
            del _login_fails[key]
    # それでも多すぎるときは、いちばん古い記録から捨てる
    while len(_login_fails) > _LOGIN_TRACK_MAX:
        oldest = min(_login_fails, key=lambda k: max(_login_fails[k]["times"] or [0]))
        del _login_fails[oldest]


def login_locked_seconds(email):
    """そのメールアドレスがロック中なら、あと何秒か（切り上げ）。ロック中でなければ 0。"""
    now = time.time()
    with _login_lock:
        rec = _login_fails.get(email)
        if rec and rec["locked_until"] > now:
            return int(rec["locked_until"] - now) + 1
    return 0


def login_record_failure(email):
    now = time.time()
    with _login_lock:
        if len(_login_fails) >= _LOGIN_TRACK_MAX:
            _login_prune(now)
        rec = _login_fails.setdefault(email, {"times": [], "locked_until": 0})
        rec["times"] = [t for t in rec["times"] if now - t < LOGIN_WINDOW_SEC]
        rec["times"].append(now)
        if len(rec["times"]) >= LOGIN_MAX_FAILS:
            rec["locked_until"] = now + LOGIN_LOCK_SEC
            rec["times"] = []
            locked = True
        else:
            locked = False
    if locked:
        # 運営管理：会員ログインが一時停止になったことを記録（多発したら警告）。メールアドレスは記録しない
        try:
            import ops
            ops.record("member_login_locked")
        except Exception:  # noqa: BLE001
            pass


def login_record_success(email):
    with _login_lock:
        _login_fails.pop(email, None)


def has_current_consent(user):
    return user.terms_agreed_version == CURRENT_TERMS_VERSION


# ---- ログインしたままの会員への再同意 ------------------------------------------
# 規約の版が上がったとき、ログインのときだけでなく、ログインしたままの会員にも、
# 次に画面を開いたときに同意画面（案内所 /auth/onboarding）を出す。
# ・画面を開く操作（ページの移動）のときだけ案内する。画面の中から裏で呼ぶ通信（画像の取得など）は止めない
#   （止めると、開いている画面が途中で動かなくなるため）
# ・ログイン・同意・規約の表示・退会・管理画面・監視の入口などは対象外（同意画面へ進めなくなったり、運営が止まったりしないように）
# ・データベースの作りは変えない（今ある「同意した版」と比べるだけ）
_CONSENT_FREE_PREFIXES = (
    "auth.", "account.", "static",
    "admin", "shop_admin.", "feedback_admin.", "announcement_admin.", "ops",
    "api_v1.", "shop_api.",
)


def _is_page_navigation():
    """ブラウザで画面を開く操作か（裏の通信ではないか）"""
    if request.method != "GET":
        return False
    mode = request.headers.get("Sec-Fetch-Mode")
    if mode:
        return mode == "navigate"
    # 古いブラウザ向け：画面を開くときは Accept に text/html が入る（裏の通信は */* など）
    return "text/html" in request.headers.get("Accept", "")


@auth_bp.before_app_request
def require_current_consent():
    endpoint = request.endpoint or ""
    if not endpoint or endpoint.startswith(_CONSENT_FREE_PREFIXES) or "healthz" in endpoint:
        return None
    if not current_user.is_authenticated or has_current_consent(current_user):
        return None
    if not _is_page_navigation():
        return None
    return redirect(url_for("auth.onboarding"))


# 新規登録の前に同意した内容（登録が終わるまでセッションに保持し、登録時に利用者情報へ保存する）
REGISTER_CONSENT_KEY = "register_consent"


def consent_form_agreed(form):
    """同意画面（利用規約・プライバシーポリシーの本文を最後まで表示した画面）から、
    現行バージョンへの同意として送られてきたか。古い本文の画面からの送信は受け付けない。"""
    return (
        form.get("agree_terms") == "on"
        and form.get("agree_privacy") == "on"
        and form.get("terms_version") == CURRENT_TERMS_VERSION
    )


def pending_register_consent():
    """新規登録の前に、現行バージョンへ同意済みなら、その同意日時（UTC）を返す。未同意なら None。"""
    consent = session.get(REGISTER_CONSENT_KEY)
    if not isinstance(consent, dict) or consent.get("version") != CURRENT_TERMS_VERSION:
        return None
    try:
        return datetime.fromisoformat(consent.get("at", ""))
    except (TypeError, ValueError):
        return None


def is_safe_next_url(target):
    """next=パラメータが、サイト内の相対パスだけであることを確認する。
    http(s)://や//example.com のような外部URLへは飛ばさない。"""
    if not target:
        return False
    if not target.startswith("/") or target.startswith("//"):
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))

    # 登録フォームより先に、利用規約とプライバシーポリシーの本文を表示して同意してもらう
    agreed_at = pending_register_consent()
    if agreed_at is None:
        if request.method == "POST":
            flash("先に利用規約とプライバシーポリシーをご確認のうえ、同意してください。")
            return redirect(url_for("auth.register"))
        return render_template("auth/register_consent.html", terms_version=CURRENT_TERMS_VERSION)

    if request.method == "POST":
        account.sweep_expired()  # 退会から30日をすぎたアカウントを、ついでに削除する
        registration.sweep_expired_pending()  # 期限（24時間）をすぎた仮登録を、ついでに削除する
        email = request.form.get("email", "").strip().lower()
        # パスワードは、ここでは受け取らない（メールの確認リンクを開いたあとに決めてもらう）

        if not EMAIL_RE.match(email):
            flash("正しいメールアドレスを入力してください。")
            return redirect(url_for("auth.register"))
        conflict = account.email_conflict_message(email)
        if conflict:
            flash(conflict)
            return redirect(url_for("auth.register"))

        # ここではまだ会員を作らない。仮登録（pending_registrations）にして、確認メールを送る。
        # 会員（users）は、メールの認証リンクで本人確認ができ、パスワードを決めてから作る（registration.py）。
        try:
            pending = registration.save_pending(email, CURRENT_TERMS_VERSION, agreed_at)
        except Exception:
            db.session.rollback()
            flash("登録に失敗しました。もう一度お試しください。")
            return redirect(url_for("auth.register"))
        if not _send_limited():
            registration.send_verification(pending)

        session.pop(REGISTER_CONSENT_KEY, None)
        session[VERIFY_EMAIL_KEY] = email
        return redirect(url_for("auth.register_sent"))

    return render_template("auth/register.html")


# ---- メール確認（仮登録 → 認証リンク → 本登録） --------------------------------
# 確認メールを送ったメールアドレス（「確認メールを送りました」の画面と、再送ボタン用）
VERIFY_EMAIL_KEY = "verify_pending_email"
_SEND_LIMIT_PER_IP = 10  # 同じ回線から、確認メールを送れる回数（1時間あたり）


def _send_limited():
    """同じ回線（IPアドレス）からの送りすぎなら True（1回数える）。"""
    ip = request.remote_addr or "unknown"
    return account._too_many("verify-ip:" + ip, _SEND_LIMIT_PER_IP)


@auth_bp.route("/register/sent")
def register_sent():
    """「確認メールを送りました」の画面。"""
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))
    email = session.get(VERIFY_EMAIL_KEY)
    if not email:
        return redirect(url_for("auth.register"))
    return render_template(
        "auth/register_sent.html",
        email=email,
        hours=registration.VERIFY_MAX_AGE // 3600,
    )


@auth_bp.route("/register/resend", methods=["GET", "POST"])
def register_resend():
    """確認メールの再送。登録の有無・制限にかかわらず、同じ表示にする（メールアドレスの存在を悟られないため）。"""
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))
    if request.method == "POST":
        registration.sweep_expired_pending()
        email = request.form.get("email", "").strip().lower()
        if EMAIL_RE.match(email) and not _send_limited():
            pending = registration.find_pending(email)
            if pending is not None:
                registration.send_verification(pending)  # 60秒に1回・24時間で5通まで（中で確かめる）
        if session.get(VERIFY_EMAIL_KEY) == email:
            flash("確認メールを送り直しました。届くまで、少しお待ちください。")
            return redirect(url_for("auth.register_sent"))
        return render_template("auth/register_resend.html", sent=True, hours=registration.VERIFY_MAX_AGE // 3600)
    return render_template("auth/register_resend.html", sent=False, hours=registration.VERIFY_MAX_AGE // 3600)


@auth_bp.route("/verify-email/<token>", methods=["GET", "POST"])
def verify_email(token):
    """メールの認証リンク。リンクを開けた人（＝メールの持ち主）が、ここでパスワードを決めて本登録する。
    開いただけでは登録しない（メールソフトの自動リンク確認などで、勝手に本登録されないように）。"""
    registration.sweep_expired_pending()
    pending = registration.pending_from_token(token)
    if pending is None:
        return render_template("auth/verify_email.html", invalid=True), 400

    if request.method == "POST":
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if len(password) < 8:
            flash("パスワードは8文字以上にしてください。")
            return redirect(url_for("auth.verify_email", token=token))
        if password != password_confirm:
            flash("パスワードが一致しません。")
            return redirect(url_for("auth.verify_email", token=token))
        result, _user = registration.complete(pending, password)
        session.pop(VERIFY_EMAIL_KEY, None)
        if result == registration.REGISTERED:
            flash("本登録が完了しました。登録したメールアドレスとパスワードで、ログインしてください。")
            return redirect(url_for("auth.login"))
        if result == registration.ALREADY_REGISTERED:
            flash("このメールアドレスは、すでに登録されています。ログインしてください。")
            return redirect(url_for("auth.login"))
        flash("本登録に失敗しました。もう一度お試しください。")
        return redirect(url_for("auth.verify_email", token=token))

    return render_template("auth/verify_email.html", invalid=False, token=token, email=pending.email)


@auth_bp.route("/register/consent", methods=["POST"])
def register_consent():
    """新規登録の前の同意（本文を最後まで表示した「同意して進む」）。同意したら登録フォームへ進む。"""
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))
    if not consent_form_agreed(request.form):
        flash("利用規約とプライバシーポリシーをご確認のうえ、同意してください。")
        return redirect(url_for("auth.register"))
    session[REGISTER_CONSENT_KEY] = {"version": CURRENT_TERMS_VERSION, "at": datetime.utcnow().isoformat()}
    return redirect(url_for("auth.register"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("smartphone"))

    if request.method == "POST":
        account.sweep_expired()  # 退会から30日をすぎたアカウントを、ついでに削除する
        registration.sweep_expired_pending()  # 期限をすぎた仮登録を、ついでに削除する
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # まちがいが続いて止められているメールアドレスは、パスワードを確かめずに断る
        wait = login_locked_seconds(email)
        if wait:
            flash("ログインに続けて失敗したため、しばらくログインできません。%d分ほど待ってから、もう一度お試しください。" % ((wait + 59) // 60))
            return redirect(url_for("auth.login"))

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            login_record_failure(email)
            # メールアドレスの存在有無を悟られないよう、共通メッセージにする
            flash("メールアドレスまたはパスワードが違います。")
            return redirect(url_for("auth.login"))
        login_record_success(email)

        # 退会の手続き中（30日以内）の会員は、ログインさせず、復活の確認画面へ進める
        restore_step = account.start_restore_if_withdrawn(user)
        if restore_step is not None:
            return restore_step

        login_user(user)
        # パスワードで本人確認した時刻（将来、Google・Appleを結びつけるときの確認に使う。identity.py）
        identity.mark_recent_auth()

        # 初回案内が未完了、または規約に同意していない（未同意/古いバージョン）場合は
        # 案内所へ。両方満たしていれば従来どおりそのまま次へ進む。
        if not user.onboarding_completed or not has_current_consent(user):
            return redirect(url_for("auth.onboarding"))

        next_url = request.form.get("next") or request.args.get("next")
        if is_safe_next_url(next_url):
            return redirect(next_url)
        return redirect(url_for("smartphone"))

    next_url = request.args.get("next", "")
    return render_template("auth/login.html", next_url=next_url if is_safe_next_url(next_url) else "")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


@auth_bp.route("/onboarding", methods=["GET", "POST"])
@login_required
def onboarding():
    already_walked_through = current_user.onboarding_completed
    consented = has_current_consent(current_user)

    if request.method == "POST":
        if consented and not already_walked_through:
            # 新規登録の前に同意済み: 案内を見終わったら完了（同意の記録は登録前のものをそのまま残す）
            current_user.onboarding_completed = True
            db.session.commit()
            return redirect(url_for("smartphone"))

        if not consent_form_agreed(request.form):
            flash("利用規約とプライバシーポリシーをご確認のうえ、同意してください。")
            return redirect(url_for("auth.onboarding"))

        current_user.onboarding_completed = True
        current_user.terms_agreed_version = CURRENT_TERMS_VERSION
        current_user.terms_agreed_at = datetime.utcnow()
        db.session.commit()
        return redirect(url_for("smartphone"))

    if already_walked_through and consented:
        # すでに案内・同意とも完了しているユーザーが、このURLを直接開いた場合は、
        # 3ステップの会話や同意フォームは出さず、規約類を確認できるだけの
        # 簡易表示にする（同意後もいつでもここに戻って確認できるようにするため）。
        return render_template("auth/onboarding.html", view="already_agreed")

    # 案内は済んでいるが、規約バージョンが変わって再同意が必要な場合は、
    # 3ステップの会話は省略し、新しい本文と同意だけを表示する。
    # 新規登録の前に同意済みで、案内がまだの場合は、会話のあとに「ミラーをはじめる」だけを表示する。
    if already_walked_through:
        view = "consent_only"
    elif consented:
        view = "walkthrough_only"
    else:
        view = "full_walkthrough"
    return render_template(
        "auth/onboarding.html",
        view=view,
        terms_version=CURRENT_TERMS_VERSION
    )


@auth_bp.route("/terms")
def terms():
    return render_template("auth/terms.html", terms_version=CURRENT_TERMS_VERSION)


@auth_bp.route("/privacy")
def privacy():
    return render_template("auth/privacy.html")
