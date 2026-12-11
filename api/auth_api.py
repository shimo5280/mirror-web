"""
api/auth_api.py ── ログイン・ログアウト・会員情報（アプリ版）
------------------------------------------------------------
  POST /api/v1/auth/login    メールアドレス・パスワードでログイン → 合言葉（トークン）を発行
  POST /api/v1/auth/logout   この端末の合言葉を無効にする
  GET  /api/v1/me            ログイン中の会員の情報（会員ID など）

ログインの確かめ方は、Web版のログイン（auth.py）と同じ部品を使う：
  ・同じメールアドレスで続けて失敗したら、しばらく止める（Web版と回数を共有）
  ・メールアドレスが登録されているかどうかを悟られないよう、失敗の返事は1種類
  ・退会の手続き中の会員はログインさせない（復活はWeb版の画面で行う）
"""

from flask import g, jsonify, request

import account
from api import api_v1_bp
from auth import (
    has_current_consent,
    login_locked_seconds,
    login_record_failure,
    login_record_success,
)
from common import tokens
from common.auth import error, token_required
from models import User

_IP_LIMIT = 30  # 同じ回線からのログインの試み（1時間あたり）


def member_json(user):
    """アプリへ返す会員情報。パスワードなどの秘密は入れない。"""
    return {
        "member_id": user.id,
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "created_at": user.created_at.isoformat() + "Z" if user.created_at else None,
        # 規約（今のバージョン）に同意済みか。false ならアプリで同意をもらう必要がある
        "terms_agreed": has_current_consent(user),
    }


def _ok(payload, status=200):
    response = jsonify(dict({"ok": True}, **payload))
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


@api_v1_bp.route("/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("bad_request", "JSON で送ってください。", 400)
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    device_name = str(data.get("device_name") or "")
    if not email or not password:
        return error("bad_request", "メールアドレスとパスワードを入力してください。", 400)

    ip = request.remote_addr or "unknown"
    if account._too_many("api-login-ip:" + ip, _IP_LIMIT):
        return error("too_many", "しばらく時間をおいてから、もう一度お試しください。", 429)

    account.sweep_expired()  # 退会から30日をすぎた会員の削除（Web版のログインと同じ）

    wait = login_locked_seconds(email)
    if wait:
        resp = error("locked", "ログインに続けて失敗したため、しばらくログインできません。", 429)
        resp.headers["Retry-After"] = str(int(wait))
        return resp

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        login_record_failure(email)
        return error("invalid_credentials", "メールアドレスまたはパスワードが違います。", 401)
    login_record_success(email)

    if account.withdrawn_at(user.id) is not None:
        # 復活は、Web版の画面（パスワードの再入力つき）で行う
        return error("withdrawn", "退会の手続き中のアカウントです。", 403)

    raw, expires_at = tokens.issue(user.id, device_name)
    return _ok({
        "token": raw,
        "token_type": "Bearer",
        "expires_at": expires_at.isoformat() + "Z",
        "member": member_json(user),
    })


@api_v1_bp.route("/auth/logout", methods=["POST"])
@token_required
def api_logout():
    tokens.revoke(g.api_token)
    return _ok({})


@api_v1_bp.route("/me", methods=["GET"])
@token_required
def api_me():
    return _ok({"member": member_json(g.member)})
