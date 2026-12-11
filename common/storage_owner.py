"""
common/storage_owner.py ── 端末内ストレージの「持ち主の印」
------------------------------------------------------------
ルナのストレージ（端末内の IndexedDB：MirrorStorageV2）の画像には、持ち主の印（ownerKey）を付けて、
ログイン中の会員の画像だけを扱う。この印は、サーバーが会員ID（users.id）から作る。

  ownerKey ＝ "m:〈保存領域ID〉:user:〈会員ID〉"
      例） m:3f9c2a…:user:12

  ・会員ID ……… 第1段階の会員ID（users.id）。会員ごとに分かれる
  ・保存領域ID … このデータベースの番号（storage_scopes の1行）。本番・テストなど、環境ごとに分かれる
    （同じサイトのアドレスのまま別のデータベースにつなぎ替えても、前の会員の画像は見えない）

画面やアプリから受け取った値で印を作ることはしない（会員IDは必ずログイン状態から決める）。

以前の印（"user:〈会員ID〉"、保存領域IDなし）の画像は、どの環境のものか確かめられないため、
今の会員には結びつけない（表示も削除もしない。引き継ぎ方は別途決める）。
"""

import hashlib
import hmac
import secrets
import threading
from datetime import datetime

from flask import current_app
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from common.models import StorageScope
from extensions import db

OWNER_PREFIX = "m:"
_cache = {"scope": None}
_lock = threading.Lock()


def scope_id():
    """このデータベースの保存領域ID。無ければ作る（ふつうはマイグレーションで作成済み）。"""
    cached = _cache["scope"]
    if cached:
        return cached
    with _lock:
        if _cache["scope"]:
            return _cache["scope"]
        row = db.session.get(StorageScope, 1)
        if row is None:
            try:
                row = StorageScope(id=1, scope_id=secrets.token_hex(16), created_at=datetime.utcnow())
                db.session.add(row)
                db.session.commit()
            except (IntegrityError, SQLAlchemyError):
                # ほぼ同時にほかの処理が作った場合は、そちらを使う
                db.session.rollback()
                row = db.session.get(StorageScope, 1)
                if row is None:
                    raise
        _cache["scope"] = row.scope_id
        return row.scope_id


def owner_key(user_id):
    """会員ID から、端末内ストレージの持ち主の印を作る。"""
    return "%s%s:user:%d" % (OWNER_PREFIX, scope_id(), int(user_id))


def work_tag(user_id):
    """会員の切り替えを画面側で見分けるための、短い目印（推測できない文字列。会員IDは読み取れない）。

    Web版の画面は、この目印が前と変わっていたら、前の会員の「作業途中のデータ」（合成の途中など）を
    読み込む前に消す（static/js/mirror-storage-v2.js）。
    """
    key = (current_app.secret_key or b"")
    if isinstance(key, str):
        key = key.encode("utf-8")
    msg = ("work-owner:" + owner_key(user_id)).encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()[:24]
