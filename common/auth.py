"""
common/auth.py ── 「今の通信は、どの会員か」をサーバー側で決める
------------------------------------------------------------
アプリ版（Android・iOS）は、通信のたびに次の見出しで合言葉（トークン）を送る：
    Authorization: Bearer mrt_xxxxxxxx
サーバーは、合言葉の表（api_tokens）から会員IDを決める。
アプリから送られた会員ID・メールアドレスなどで会員を決めることは、一切しない
（ほかの会員IDを指定して、別の会員になりすますことはできない）。

Web版は、これまでどおりログインのクッキー（Flask-Login）で会員を決める。この部品は使わない。
"""

from functools import wraps

from flask import g, jsonify, request

from account import withdrawn_at
from common import tokens
from extensions import db
from models import User


def error(code, message, status):
    """API の失敗の返し方（どの入口でも同じ形にする）。"""
    response = jsonify({"ok": False, "error": {"code": code, "message": message}})
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _bearer():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    return header[len("Bearer "):].strip()


def member_from_token():
    """合言葉から (会員, 合言葉の行) を返す。使えない合言葉なら (None, None)。"""
    raw = _bearer()
    if not raw:
        return None, None
    row = tokens.find(raw)
    if row is None:
        return None, None
    user = db.session.get(User, row.user_id)
    if user is None:
        # 合言葉が存在しない会員を指している（本来あり得ない）。運営管理に記録（緊急）。会員IDは記録しない
        try:
            import ops
            ops.record("data_integrity", "アプリ用ログイン（合言葉）", None, "合言葉の持ち主の会員が見つかりません")
        except Exception:  # noqa: BLE001
            pass
        return None, None
    # 退会の手続き中の会員は、ログインしていない扱い（Web版と同じ）
    if withdrawn_at(user.id) is not None:
        return None, None
    return user, row


def token_required(view):
    """アプリ版の入口に付ける。合言葉で会員が決まったときだけ進む。
    決まった会員は g.member（会員）・g.member_id（会員ID）・g.api_token（合言葉の行）で使う。"""

    @wraps(view)
    def wrapper(*args, **kwargs):
        user, row = member_from_token()
        if user is None:
            return error("unauthorized", "ログインしてください。", 401)
        g.member = user
        g.member_id = user.id
        g.api_token = row
        return view(*args, **kwargs)

    return wrapper
