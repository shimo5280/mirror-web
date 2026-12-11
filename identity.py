"""
identity.py
------------------------------------------------------------
Google・Apple ログインを「同じ会員（users.id）」に結びつけるための土台。

今回は土台だけ（Google・Appleとの本格的な接続、画面、外部サービスへの登録はまだ）。
将来、Google・Apple のIDトークンを確かめる処理ができたら、その結果（sub・メール・確認済みか）を
ここへ渡して使う。

決まりごと：
・会員を見分けるのは、Google・Appleの「固定の識別番号（sub）」。メールアドレスではない
・(provider, sub) は一意（user_identities の一意制約）。同じ識別番号で、2人目の会員はできない
・メールアドレスが同じというだけで、既存の会員に自動で結びつけない（自動統合しない）
・既存の会員に Google・Apple を結びつけるのは、その会員が「パスワードで本人確認をした直後」だけ
  （ログインした直後など。RECENT_AUTH_SECONDS 以内）
"""

import time
from datetime import datetime

from flask import session
from sqlalchemy.exc import IntegrityError

from extensions import db
from identity_models import UserIdentity
from models import User

PROVIDERS = ("google", "apple")

RECENT_AUTH_KEY = "auth_confirmed_at"
RECENT_AUTH_SECONDS = 10 * 60  # 本人確認から、結びつけを許す時間（10分）


class IdentityError(Exception):
    """結びつけできないとき。message は画面に出せる日本語。"""


# ------------------------------------------------------------
# 「パスワードで本人確認した直後か」
# ------------------------------------------------------------
def mark_recent_auth():
    """パスワードでの本人確認（ログインなど）が済んだ時刻を、このブラウザのセッションに記録する。"""
    session[RECENT_AUTH_KEY] = time.time()


def has_recent_auth(max_age=RECENT_AUTH_SECONDS):
    at = session.get(RECENT_AUTH_KEY)
    try:
        return at is not None and time.time() - float(at) <= max_age
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------
# 調べる
# ------------------------------------------------------------
def _check(provider, subject):
    if provider not in PROVIDERS:
        raise IdentityError("対応していないログイン方法です。")
    if not subject or not isinstance(subject, str) or len(subject) > 255:
        raise IdentityError("ログイン情報を確認できませんでした。")


def find_identity(provider, subject):
    _check(provider, subject)
    return UserIdentity.query.filter_by(provider=provider, subject=subject).first()


def identities_of(user_id):
    return UserIdentity.query.filter_by(user_id=user_id).all()


# 外部ログインのときに、どうするか
LOGIN = "login"                # 結びついた会員がいる → その会員としてログイン
NEEDS_LINK = "needs_link"      # 同じメールアドレスの会員がいる → 自動統合せず、既存の方法でログインしてから結びつける案内
NEW_ACCOUNT = "new_account"    # どちらもいない → 規約に同意してもらって、新しい会員を作る（作る処理は今後）


def plan_external_sign_in(provider, subject, email=None, email_verified=False):
    """Google・Appleで本人確認が済んだあとに、どうするかを決める（DBは変えない）。

    戻り値： (LOGIN, 会員) / (NEEDS_LINK, None) / (NEW_ACCOUNT, None)
    """
    found = find_identity(provider, subject)
    if found is not None:
        user = db.session.get(User, found.user_id)
        if user is not None:
            return LOGIN, user
    email = (email or "").strip().lower()
    # メールアドレスが同じ会員がいても、ここで結びつけない（自動統合しない）
    # メールアドレスを確認済みかどうかにかかわらず、「既存の方法でログイン → 結びつける」へ案内する
    if email and User.query.filter_by(email=email).first() is not None:
        return NEEDS_LINK, None
    return NEW_ACCOUNT, None


# ------------------------------------------------------------
# 結びつける
# ------------------------------------------------------------
def link_identity(user, provider, subject, email=None, email_verified=False):
    """既存の会員に Google・Apple を結びつける。本人確認の直後（has_recent_auth）だけ。

    ・同じ識別番号がほかの会員に結びついていたら、断る
    ・同じ会員に、すでに同じ識別番号が結びついていたら、何もしない（その行を返す）
    """
    _check(provider, subject)
    if user is None or not getattr(user, "id", None):
        raise IdentityError("ログインしてから、もう一度お試しください。")
    if not has_recent_auth():
        raise IdentityError("安全のため、もう一度パスワードを入力して本人確認をしてから、連携してください。")

    existing = find_identity(provider, subject)
    if existing is not None:
        if existing.user_id == user.id:
            return existing
        raise IdentityError("このアカウントは、すでに別の会員に連携されています。")

    row = UserIdentity(
        user_id=user.id,
        provider=provider,
        subject=subject,
        email=(email or "").strip().lower() or None,
        email_verified=bool(email_verified),
    )
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        # ほぼ同時に、同じ識別番号がほかの会員に結びついた場合（一意制約で止まる）
        db.session.rollback()
        raise IdentityError("このアカウントは、すでに別の会員に連携されています。")
    return row


def touch(identity_row):
    """その方法でログインした時刻を残す。"""
    identity_row.last_used_at = datetime.utcnow()
    db.session.commit()
