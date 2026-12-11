"""
feedback.py
------------------------------------------------------------
「アンケート付きお問い合わせフォーム」の画面・送信・管理者用の確認画面。

ブループリントは2つ：
  feedback_bp        /feedback         ログイン中の会員が使う（フォーム表示と送信）
  feedback_admin_bp  /admin/feedback   管理者専用（回答の確認・項目ごとの集計・対応状況の変更）

・既存のファイルは変更していない。管理者の確認は、既存 admin.py の admin_required を
  そのまま使う（新しいログインは作らない）。会員の確認は flask_login の login_required。
・返信先は新しく聞かない。会員登録のメールアドレス（users.email）を使う。
  「返信が必要」にチェックがあるときだけ、管理画面に表示する。
・画像は受け取らない。文字（選択肢と自由記入）だけを保存する。
・二重送信：画面を開いたときに1回きりの送信キー（session）を発行し、送信時に使い切る。
  同じキーでの2回目は保存せず、「すでに送信済み」と返す。
"""

import secrets

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from admin import admin_required, current_admin
from extensions import db
import feedback_notify
from feedback_models import (
    CATEGORY_LABELS,
    STATUS_LABELS,
    STATUS_NEW,
    FeedbackAnswer,
    FeedbackSubmission,
)

feedback_bp = Blueprint("feedback", __name__, url_prefix="/feedback")
feedback_admin_bp = Blueprint("feedback_admin", __name__, url_prefix="/admin/feedback")

SURVEY_VERSION = "1"
NONCE_KEY = "feedback_nonce"

MAX_DETAIL = 500   # 「不具合があった」の詳しい内容
MAX_BODY = 2000    # お問い合わせ本文
PAGE_SIZE = 50

# 「不具合があった」を選ぶと、詳しい内容の入力欄が出る
BUG = "bug"
UNUSED = "unused"

# ------------------------------------------------------------
# アンケートの質問（8問）。選択肢は (キー, 表示文言)。
# 質問を直したいときは、この一覧だけを変えればよい（画面は、ここから作られる）。
# 項目名(short)は、管理画面の「どの機能に不具合が集中しているか」の見出しに使う。
# ------------------------------------------------------------
_SCALE4 = [("great", "とても良かった"), ("good", "良かった"), ("so_so", "あまり良くなかった"), ("poor", "良くなかった")]

QUESTIONS = [
    {
        "no": 1, "short": "ミラーの操作",
        "text": "ミラーの操作は分かりやすかったですか？",
        "options": [("easy", "とても分かりやすい"), ("ok", "まあまあ分かる"), ("hard", "分かりにくい"), (BUG, "不具合があった")],
    },
    {
        "no": 2, "short": "写真の取り込み",
        "text": "写真の取り込みは簡単でしたか？",
        "options": [("easy", "簡単だった"), ("ok", "まあまあ"), ("hard", "難しかった"), (UNUSED, "使っていない"), (BUG, "不具合があった")],
    },
    {
        "no": 3, "short": "服の合成操作",
        "text": "服の合成操作は使いやすかったですか？",
        "options": [("easy", "使いやすい"), ("ok", "まあまあ"), ("hard", "使いにくい"), (UNUSED, "使っていない"), (BUG, "不具合があった")],
    },
    {
        "no": 4, "short": "合成写真の仕上がり",
        "text": "合成写真の仕上がりはいかがでしたか？",
        "options": [("great", "とてもきれい"), ("good", "良い"), ("poor", "いまいち"), (UNUSED, "使っていない"), (BUG, "不具合があった")],
    },
    {
        "no": 5, "short": "ルナ案内所",
        "text": "ルナ案内所の説明は分かりやすかったですか？",
        "options": [("easy", "分かりやすい"), ("ok", "まあまあ"), ("hard", "分かりにくい"), (UNUSED, "見ていない"), (BUG, "不具合があった")],
    },
    {
        "no": 6, "short": "保存した写真",
        "text": "保存した写真は探しやすかったですか？",
        "options": [("easy", "探しやすい"), ("ok", "まあまあ"), ("hard", "探しにくい"), (UNUSED, "使っていない"), (BUG, "不具合があった")],
    },
    {
        "no": 7, "short": "ミラールーム",
        "text": "ミラールームの表示や演出はいかがでしたか？",
        "options": [("great", "とても良い"), ("good", "良い"), ("poor", "いまいち"), (UNUSED, "使っていない"), (BUG, "不具合があった")],
    },
    {
        "no": 8, "short": "今後の利用",
        "text": "今後もミラーを使いたいと思いますか？",
        "options": [("yes", "ぜひ使いたい"), ("maybe", "たぶん使う"), ("not_sure", "どちらでもない"), ("no", "あまり使いたくない")],
    },
]
QUESTION_BY_NO = {q["no"]: q for q in QUESTIONS}


def _label_of(question_no, choice_key):
    for key, label in QUESTION_BY_NO[question_no]["options"]:
        if key == choice_key:
            return label
    return choice_key


def _has_answered_before(user):
    """この会員が、過去にアンケートへ回答したことがあるか。"""
    return (
        db.session.query(FeedbackSubmission.id)
        .filter_by(user_id=user.id, survey_answered=True)
        .first()
        is not None
    )


def _new_nonce():
    nonce = secrets.token_urlsafe(16)
    session[NONCE_KEY] = nonce
    return nonce


# ------------------------------------------------------------
# 会員側：フォームの表示と送信
# ------------------------------------------------------------

@feedback_bp.route("", methods=["GET"])
@feedback_bp.route("/", methods=["GET"])
@login_required
def form():
    response = render_template(
        "feedback.html",
        questions=[{"no": q["no"], "text": q["text"], "options": q["options"]} for q in QUESTIONS],
        categories=list(CATEGORY_LABELS.items()),
        answered_before=_has_answered_before(current_user),
        nonce=_new_nonce(),
        max_detail=MAX_DETAIL,
        max_body=MAX_BODY,
    )
    return response, 200, {"Cache-Control": "no-store"}


def _error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


@feedback_bp.route("/submit", methods=["POST"])
@login_required
def submit():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("送信内容が正しくありません。")

    # --- 二重送信の防止：1回きりの送信キーを使い切る ---
    sent_nonce = data.get("nonce")
    saved_nonce = session.get(NONCE_KEY)
    if not saved_nonce or not isinstance(sent_nonce, str) or not secrets.compare_digest(sent_nonce, saved_nonce):
        return _error("すでに送信済みか、画面の有効期限が切れています。送信されていない場合は、画面を開き直してください。", 409)

    # --- アンケート部分（任意）---
    raw_answers = data.get("answers") or {}
    if not isinstance(raw_answers, dict):
        return _error("アンケートの内容が正しくありません。")
    answers = []
    for key, value in raw_answers.items():
        try:
            no = int(key)
        except (TypeError, ValueError):
            return _error("アンケートの内容が正しくありません。")
        if no not in QUESTION_BY_NO or not isinstance(value, dict):
            return _error("アンケートの内容が正しくありません。")
        choice = value.get("choice")
        valid_keys = {k for k, _ in QUESTION_BY_NO[no]["options"]}
        if choice not in valid_keys:
            return _error("アンケートの選択肢が正しくありません。")
        detail = None
        if choice == BUG:
            # 詳しい内容は「不具合があった」のときだけ受け取る（任意）
            detail = str(value.get("detail") or "").strip()[:MAX_DETAIL] or None
        answers.append(FeedbackAnswer(question_no=no, choice_key=choice, detail=detail))

    # --- お問い合わせ部分（任意）---
    inquiry = data.get("inquiry")
    category = body = None
    reply_wanted = False
    if inquiry:
        if not isinstance(inquiry, dict):
            return _error("お問い合わせの内容が正しくありません。")
        category = inquiry.get("category")
        body = str(inquiry.get("body") or "").strip()
        if category not in CATEGORY_LABELS:
            return _error("問い合わせの種類を選んでください。")
        if not body:
            return _error("お問い合わせの内容を入力してください。")
        if len(body) > MAX_BODY:
            return _error("お問い合わせの内容は%d文字以内にしてください。" % MAX_BODY)
        reply_wanted = bool(inquiry.get("reply_wanted"))

    if not answers and not inquiry:
        return _error("アンケートに答えるか、お問い合わせを入力してください。")

    submission = FeedbackSubmission(
        user_id=current_user.id,
        survey_answered=bool(answers),
        survey_version=SURVEY_VERSION if answers else None,
        inquiry_category=category,
        inquiry_body=body,
        reply_wanted=reply_wanted,
        status=STATUS_NEW,
        answers=answers,
    )
    try:
        db.session.add(submission)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        # 保存できなかったので、送信キーは使い切らない（もう一度送れる）
        return _error("保存に失敗しました。時間をおいてもう一度お試しください。", 500)

    session.pop(NONCE_KEY, None)  # 保存できたので、このキーは使い切り
    # 管理者へのメール通知（設定がONのときだけ）。失敗しても、保存済みの送信は成功のまま。
    feedback_notify.notify_new_submission(submission)
    return jsonify({"ok": True, "survey": bool(answers), "inquiry": bool(inquiry)})


# ------------------------------------------------------------
# 管理者側：確認・集計
# ------------------------------------------------------------

def _tables_ready():
    from sqlalchemy import inspect

    names = set(inspect(db.engine).get_table_names())
    return {"feedback_submissions", "feedback_answers"} <= names


def _summary():
    """質問ごとの集計。選択肢ごとの人数と、不具合があった人数。"""
    rows = (
        db.session.query(FeedbackAnswer.question_no, FeedbackAnswer.choice_key, func.count(FeedbackAnswer.id))
        .group_by(FeedbackAnswer.question_no, FeedbackAnswer.choice_key)
        .all()
    )
    counts = {}
    for no, choice, n in rows:
        counts.setdefault(no, {})[choice] = n

    summary = []
    for q in QUESTIONS:
        c = counts.get(q["no"], {})
        total = sum(c.values())
        summary.append({
            "no": q["no"],
            "short": q["short"],
            "text": q["text"],
            "total": total,
            "bug": c.get(BUG, 0),
            "options": [{"label": label, "count": c.get(key, 0), "is_bug": key == BUG} for key, label in q["options"]],
        })
    return summary


@feedback_admin_bp.route("", methods=["GET"])
@feedback_admin_bp.route("/", methods=["GET"])
@admin_required
def index():
    admin = current_admin()
    if not _tables_ready():
        return render_template("admin/feedback.html", admin=admin, ready=False), 200

    status = request.args.get("status", "")
    kind = request.args.get("kind", "")  # "inquiry" | "survey" | ""
    page = max(request.args.get("page", 1, type=int), 1)

    query = FeedbackSubmission.query
    if status in STATUS_LABELS:
        query = query.filter(FeedbackSubmission.status == status)
    if kind == "inquiry":
        query = query.filter(FeedbackSubmission.inquiry_category.isnot(None))
    elif kind == "survey":
        query = query.filter(FeedbackSubmission.survey_answered.is_(True))
    total = query.count()
    items = (
        query.order_by(FeedbackSubmission.created_at.desc(), FeedbackSubmission.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
        .all()
    )

    rows = []
    for s in items:
        rows.append({
            "id": s.id,
            "created_at": s.created_at,
            "status": s.status,
            "status_label": STATUS_LABELS.get(s.status, s.status),
            "category": CATEGORY_LABELS.get(s.inquiry_category) if s.inquiry_category else None,
            "body": s.inquiry_body,
            "reply_wanted": s.reply_wanted,
            # 返信が必要と言われたときだけ、会員のメールアドレスを出す
            "reply_to": s.user.email if (s.reply_wanted and s.user) else None,
            "user_gone": s.user_id is None,
            "answers": [
                {"no": a.question_no, "short": QUESTION_BY_NO[a.question_no]["short"],
                 "label": _label_of(a.question_no, a.choice_key), "is_bug": a.choice_key == BUG, "detail": a.detail}
                for a in s.answers if a.question_no in QUESTION_BY_NO
            ],
        })

    return render_template(
        "admin/feedback.html",
        admin=admin,
        ready=True,
        summary=_summary(),
        rows=rows,
        status=status,
        kind=kind,
        page=page,
        total=total,
        has_next=page * PAGE_SIZE < total,
        statuses=list(STATUS_LABELS.items()),
        submission_count=db.session.query(func.count(FeedbackSubmission.id)).scalar(),
    )


@feedback_admin_bp.route("/<int:submission_id>/status", methods=["POST"])
@admin_required
def set_status(submission_id):
    new_status = request.form.get("status", "")
    if new_status not in STATUS_LABELS:
        abort(400)
    submission = db.session.get(FeedbackSubmission, submission_id)
    if submission is None:
        abort(404)
    submission.status = new_status
    db.session.commit()
    flash("対応状況を変更しました。")
    return redirect(request.form.get("back") if (request.form.get("back") or "").startswith("/admin/feedback") else url_for("feedback_admin.index"))


# ------------------------------------------------------------
# 管理者側：通知設定（通知先メール・ON/OFF・テストメール）
# ------------------------------------------------------------

def _notify_table_ready():
    from sqlalchemy import inspect

    return "feedback_notify_settings" in set(inspect(db.engine).get_table_names())


def _notify_page(**extra):
    ctx = dict(
        admin=current_admin(),
        ready=_notify_table_ready(),
        mail_ok=feedback_notify.mail_configured(),
    )
    ctx.update(extra)
    if ctx["ready"] and "form" not in ctx:
        ctx["form"] = feedback_notify.settings_view()
    if ctx["ready"]:
        ctx["saved"] = feedback_notify.settings_view()
    return render_template("admin/feedback_notify.html", **ctx)


@feedback_admin_bp.route("/notify", methods=["GET", "POST"])
@admin_required
def notify_settings():
    if request.method == "GET" or not _notify_table_ready():
        return _notify_page()

    email = (request.form.get("notify_email") or "").strip()
    form = {
        "email": email,
        "inquiry": request.form.get("notify_inquiry") == "on",
        "survey_only": request.form.get("notify_survey_only") == "on",
    }
    error = feedback_notify.validate_email(email)
    if error:
        flash(error)
        return _notify_page(form=form), 400
    try:
        feedback_notify.save_settings(email, form["inquiry"], form["survey_only"])
    except SQLAlchemyError:
        db.session.rollback()
        flash("保存に失敗しました。もう一度お試しください。")
        return _notify_page(form=form), 500
    flash("通知設定を保存しました。")
    return redirect(url_for("feedback_admin.notify_settings"))


@feedback_admin_bp.route("/notify/test", methods=["POST"])
@admin_required
def notify_test():
    """保存済みの通知先に、テストメールを1通送る（管理者だけ）。"""
    if not _notify_table_ready():
        flash("通知設定のテーブルが、まだ作られていません。")
        return redirect(url_for("feedback_admin.notify_settings"))
    settings = feedback_notify.settings_view()
    if not settings["email"]:
        flash("先に、通知先メールアドレスを保存してください。")
    elif not feedback_notify.mail_configured():
        flash("メール送信の設定（環境変数 MAIL_USERNAME / MAIL_PASSWORD）がありません。")
    else:
        error = feedback_notify.send_mail(
            settings["email"],
            "【ミラー】テストメール",
            "これは、ミラーの通知設定のテストメールです。\nこのメールが届いていれば、通知の設定は正しく動いています。",
        )
        feedback_notify._record_result(error)
        if error:
            flash("テストメールを送れませんでした：" + error)
        else:
            flash("テストメールを送りました（%s）。届いているか、受信箱を確認してください。" % settings["email"])
    return redirect(url_for("feedback_admin.notify_settings"))
