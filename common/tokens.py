"""
common/tokens.py ── アプリ版のログイン用の合言葉（トークン）
------------------------------------------------------------
・ログインに成功したら、ランダムな合言葉を1つ作ってアプリへ渡す（mrt_ で始まる文字列）
・サーバーには合言葉のハッシュ（SHA-256）だけを保存する
・有効期限は30日。使うたびに30日に延長する（毎日の書き込みは1日1回まで）
・1人の会員につき、端末は10台まで（11台目でログインすると、いちばん古い端末の合言葉を無効にする）
・無効にするとき：その端末のログアウト／パスワードの変更・再設定／退会／完全削除
"""

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError

from common.models import ApiToken
from extensions import db

TOKEN_PREFIX = "mrt_"
TOKEN_TTL = timedelta(days=30)
TOUCH_EVERY = timedelta(days=1)   # 期限の延長（DBへの書き込み）は1日1回まで
MAX_TOKENS_PER_MEMBER = 10


def _hash(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue(user_id, device_name=None):
    """会員 user_id の合言葉を新しく作る。(合言葉, 有効期限) を返す。合言葉はこのときだけ分かる。"""
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = datetime.utcnow()
    name = (device_name or "").strip()[:100] or None
    row = ApiToken(
        user_id=user_id,
        token_hash=_hash(raw),
        device_name=name,
        created_at=now,
        last_used_at=now,
        expires_at=now + TOKEN_TTL,
    )
    db.session.add(row)
    db.session.flush()
    # 端末の数の上限：古いものから無効にする
    rows = (
        ApiToken.query.filter_by(user_id=user_id)
        .order_by(ApiToken.last_used_at.desc(), ApiToken.id.desc())
        .all()
    )
    for old in rows[MAX_TOKENS_PER_MEMBER:]:
        db.session.delete(old)
    db.session.commit()
    return raw, row.expires_at


def find(raw):
    """合言葉から、その行を返す。形が違う・見つからない・期限切れなら None。期限内なら期限を延長する。"""
    if not raw or not isinstance(raw, str) or not raw.startswith(TOKEN_PREFIX) or len(raw) > 200:
        return None
    try:
        row = ApiToken.query.filter_by(token_hash=_hash(raw)).first()
        if row is None:
            return None
        now = datetime.utcnow()
        if row.expires_at <= now:
            db.session.delete(row)  # 期限切れは消しておく
            db.session.commit()
            return None
        if row.last_used_at is None or now - row.last_used_at >= TOUCH_EVERY:
            row.last_used_at = now
            row.expires_at = now + TOKEN_TTL
            db.session.commit()
        return row
    except SQLAlchemyError:
        db.session.rollback()
        return None


def revoke(row):
    """その端末の合言葉だけを無効にする（アプリのログアウト）。"""
    db.session.delete(row)
    db.session.commit()


def revoke_all(user_id, commit=True):
    """その会員の合言葉をすべて無効にする（パスワードの変更・再設定、退会、完全削除）。"""
    if user_id is None:
        return 0
    try:
        count = ApiToken.query.filter_by(user_id=user_id).delete(synchronize_session=False)
        if commit:
            db.session.commit()
        return count
    except SQLAlchemyError:
        db.session.rollback()
        return 0
