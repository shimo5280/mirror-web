"""
ops/health.py ── 外部監視用の入口 /healthz
------------------------------------------------------------
外部監視サービスが5分ごとに開く。返すのは「ok」（200）か「ng」（503）だけで、
中の構造・エラーの詳細・個人情報は一切出さない。

  ng になるとき：
    ・データベースにつながらない（→ 緊急の警告も記録・直接メール）
    ・本番などで、警告メールを届けられない状態（メール設定が無い／通知先が無い／
      未解消の警告があるのに、最後の警告メールが失敗している）
      → Gmail の障害で警告メールが届かなくても、外部監視が「ng」で知らせてくれる

  点検は30秒に1回まで（そのあいだは前の結果を返す）。大量に開かれても、データベースを何度も叩かない。
  ついでに、運営管理の見回り（解消の確認・再通知・古い記録の削除）も行う（1分に1回まで）。
  さらに、時間が来た容量・負荷の点検（ops/monitor.py）を裏で動かす（返事は待たせない。重なりはDBの印で防ぐ）。

  制約（Gmail について）：
    Gmail の障害は「警告メールを送ろうとして失敗したとき」に初めて分かる。警告メールを送っていない間は、
    Gmail が使えなくなっていても検知できない（未解消の警告が無いあいだは「ok」のまま）。
"""

import threading
import time

from flask import Blueprint, Response, current_app
from sqlalchemy import text
from sqlalchemy.orm import Session

from extensions import db
from ops import core, monitor

health_bp = Blueprint("ops_health", __name__)

CACHE_SECONDS = 30
_cache = {"at": 0.0, "ok": True}
_lock = threading.Lock()


def _check():
    try:
        with Session(db.engine) as s:
            s.execute(text("SELECT 1"))
    except Exception as e:  # noqa: BLE001
        core.record("db_unavailable", "外部監視の点検（/healthz）", type(e).__name__, str(e))
        return False
    core.sweep()
    try:
        monitor.run_due_checks_in_background(current_app._get_current_object())
    except Exception:  # noqa: BLE001
        pass
    try:
        return core.notify_problem() is None
    except Exception:  # noqa: BLE001
        return False


@health_bp.route("/healthz", methods=["GET", "HEAD"])
def healthz():
    now = time.time()
    run = False
    with _lock:
        if now - _cache["at"] >= CACHE_SECONDS:
            _cache["at"] = now  # 同時に来ても、点検は1回だけ
            run = True
    if run:
        _cache["ok"] = _check()
    ok = _cache["ok"]
    resp = Response("ok" if ok else "ng", status=200 if ok else 503, mimetype="text/plain")
    resp.headers["Cache-Control"] = "no-store"
    return resp
