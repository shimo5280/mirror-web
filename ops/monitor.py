"""
ops/monitor.py ── 運営管理②：容量・負荷の点検
------------------------------------------------------------
点検の種類と間隔：
  server      5分ごと   メモリ・CPU（コンテナ全体の簡易測定）・アクセス数・応答時間
  db          1時間ごと データベースの使用容量（上限は管理画面で設定）
  cloudinary  1時間ごと Cloudinary の利用量（管理用API「usage」。1時間500回の制限に対して1時間1回）

いつ動くか：
  外部監視が /healthz を5分ごとに開いたとき、「時間が来た点検」だけを裏で動かす（/healthz の返事は待たせない）。
  ・「点検中」の印と最終点検日時を ops_check_state に持ち、データベースの条件つき更新で取り合うので、
    サーバー・プロセスが複数あっても、同じ点検が重ならない
  ・/healthz が大量に開かれても、時間が来ていない点検は動かない
  ・利用者の画面の処理の中では、点検をしない（記録はアクセス数と応答時間を数えるだけ）
  ・運営管理の画面の「今すぐ点検」でも動かせる（Cloudinary は10分に1回まで）

点検に失敗したら「取得不能」とし、正常とは表示しない。3回続けて失敗したら警告にする。
"""

import logging
import os
import statistics
import threading
import time
from datetime import datetime, timedelta

from flask import g, request
from sqlalchemy import func, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from extensions import db
from ops import core
from ops.models import OpsCheckState, OpsMetric

logger = logging.getLogger("ops")

CHECKS = {  # 名前: (間隔, 画面に出す名前)
    "server": (timedelta(minutes=5), "サーバーの負荷"),
    "db": (timedelta(hours=1), "データベースの容量"),
    "cloudinary": (timedelta(hours=1), "Cloudinary の利用量"),
}
# 運営管理③：点検の仕組みに乗せて動かす仕事（容量・負荷のカードには出さない）
JOBS = {
    "members": (timedelta(hours=1), "会員・利用状況の集計"),
    "weekly_report": (timedelta(minutes=10), "週1回の運営状況報告"),
}
NAMES = dict(CHECKS, **JOBS)
LOCK_TIME = timedelta(minutes=5)          # 「点検中」の印の有効時間（途中で止まっても5分で外れる）
MANUAL_MIN = {"cloudinary": timedelta(minutes=10)}  # 「今すぐ点検」でも、これより短い間隔では動かさない
FAILS_FOR_ALERT = 3
CPU_SUSTAIN = 3                           # CPU は3回続けて（約15分）基準を超えたら
MIN_SAMPLES_FOR_RESP = 20                 # 応答時間は、5分間に20件以上のときだけ判定
SERVER_KEEP_DAYS = 7
CAPACITY_DETAIL_DAYS = 30
METRIC_KEEP_DAYS = 400
UNKNOWN_LIMIT = 1 << 60                   # cgroup の「上限なし」はとても大きな数になる

_running = {"flag": False}
_run_lock = threading.Lock()


# ------------------------------------------------------------
# アクセス数・応答時間（このプロセスの中だけで数える。画面の処理を重くしない）
# ------------------------------------------------------------
_req = {"count": 0, "errors5xx": 0, "durations": [], "since": time.time()}
_req_lock = threading.Lock()
_MAX_DURATIONS = 5000
_SKIP_PREFIXES = ("/static/", "/healthz")


def _before():
    g._ops_t0 = time.perf_counter()


def _after(response):
    try:
        t0 = getattr(g, "_ops_t0", None)
        if t0 is None or request.path.startswith(_SKIP_PREFIXES):
            return response
        ms = (time.perf_counter() - t0) * 1000.0
        with _req_lock:
            _req["count"] += 1
            if response.status_code >= 500:
                _req["errors5xx"] += 1
            if len(_req["durations"]) < _MAX_DURATIONS:
                _req["durations"].append(ms)
    except Exception:  # noqa: BLE001
        pass
    return response


def _take_request_stats():
    with _req_lock:
        snap = dict(_req)
        _req.update({"count": 0, "errors5xx": 0, "durations": [], "since": time.time()})
    return snap


def init_app(app):
    app.before_request(_before)
    app.after_request(_after)


# ------------------------------------------------------------
# メモリ・CPU（コンテナ全体の簡易測定。読めなければ None）
# ------------------------------------------------------------
def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:  # noqa: BLE001
        return None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def container_memory():
    """(使用中のバイト数, 上限のバイト数 or None, 方式)。ページキャッシュの一部（inactive_file）は除く。"""
    # cgroup v2
    cur = _int(_read("/sys/fs/cgroup/memory.current"))
    if cur is not None:
        mx = _read("/sys/fs/cgroup/memory.max")
        limit = None if (mx in (None, "max")) else _int(mx)
        stat = _read("/sys/fs/cgroup/memory.stat") or ""
        inactive = 0
        for line in stat.splitlines():
            if line.startswith("inactive_file "):
                inactive = _int(line.split()[1]) or 0
        return max(cur - inactive, 0), (limit if limit and limit < UNKNOWN_LIMIT else None), "cgroup v2"
    # cgroup v1
    cur = _int(_read("/sys/fs/cgroup/memory/memory.usage_in_bytes"))
    if cur is not None:
        limit = _int(_read("/sys/fs/cgroup/memory/memory.limit_in_bytes"))
        stat = _read("/sys/fs/cgroup/memory/memory.stat") or ""
        inactive = 0
        for line in stat.splitlines():
            if line.startswith("total_inactive_file "):
                inactive = _int(line.split()[1]) or 0
        return max(cur - inactive, 0), (limit if limit and limit < UNKNOWN_LIMIT else None), "cgroup v1"
    return None, None, None


def process_rss():
    """このプロセスだけのメモリ（参考値）。"""
    status = _read("/proc/self/status") or ""
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            kb = _int(line.split()[1])
            return kb * 1024 if kb is not None else None
    return None


def _cpu_usage_seconds():
    """(コンテナが使ったCPU時間の合計（秒）, 使えるCPUの数)。"""
    stat = _read("/sys/fs/cgroup/cpu.stat")
    if stat:
        usec = None
        for line in stat.splitlines():
            if line.startswith("usage_usec "):
                usec = _int(line.split()[1])
        cpus = None
        mx = _read("/sys/fs/cgroup/cpu.max")
        if mx and not mx.startswith("max"):
            q, p = (mx.split() + ["100000"])[:2]
            if _int(q) and _int(p):
                cpus = _int(q) / _int(p)
        if usec is not None:
            return usec / 1e6, cpus or (os.cpu_count() or 1)
    ns = _int(_read("/sys/fs/cgroup/cpuacct/cpuacct.usage"))
    if ns is not None:
        q = _int(_read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"))
        p = _int(_read("/sys/fs/cgroup/cpu/cpu.cfs_period_us"))
        cpus = (q / p) if (q and q > 0 and p) else (os.cpu_count() or 1)
        return ns / 1e9, cpus
    return None, None


_cpu_prev = {"usage": None, "at": None}


def container_cpu_pct():
    """前回の点検からの、コンテナ全体の平均CPU使用率（%）。初回や読めないときは None。"""
    used, cpus = _cpu_usage_seconds()
    now = time.time()
    prev_used, prev_at = _cpu_prev["usage"], _cpu_prev["at"]
    _cpu_prev.update({"usage": used, "at": now})
    if used is None or prev_used is None or prev_at is None or now - prev_at < 1:
        return None
    pct = (used - prev_used) / ((now - prev_at) * (cpus or 1)) * 100.0
    return max(0.0, min(pct, 100.0 * 4))


# ------------------------------------------------------------
# 点検の取り合い（複数のサーバー・プロセスでも重ならない）
# ------------------------------------------------------------
def _ensure_rows(s):
    have = {r.name for r in s.query(OpsCheckState.name).all()}
    for name in NAMES:
        if name not in have:
            try:
                s.add(OpsCheckState(name=name, status="never", consecutive_failures=0))
                s.commit()
            except IntegrityError:
                s.rollback()


def _claim(s, name, force):
    """この点検を「点検中」にできたら True（ほかのプロセスが点検中・時間が来ていない なら False）。"""
    now = datetime.utcnow()
    interval = NAMES[name][0]
    due_before = now - (MANUAL_MIN.get(name, timedelta(0)) if force else interval)
    cond = (OpsCheckState.name == name) & (
        (OpsCheckState.lock_until.is_(None)) | (OpsCheckState.lock_until < now)
    ) & (
        (OpsCheckState.last_started_at.is_(None)) | (OpsCheckState.last_started_at <= due_before)
    )
    res = s.execute(update(OpsCheckState).where(cond).values(lock_until=now + LOCK_TIME, last_started_at=now))
    s.commit()
    return res.rowcount == 1


def _finish(s, name, status, summary, ok, count_fail=True):
    row = s.get(OpsCheckState, name)
    now = datetime.utcnow()
    row.last_finished_at = now
    row.lock_until = None
    row.status = status
    row.summary = (summary or "")[:300]
    if ok:
        row.last_ok_at = now
        row.consecutive_failures = 0
    elif count_fail:
        row.consecutive_failures = (row.consecutive_failures or 0) + 1
    else:
        row.consecutive_failures = 0  # 設定が無いだけ（取得を試みて失敗したわけではない）
    s.commit()
    return row.consecutive_failures


def run_due_checks(force=False):
    """時間が来た点検を動かす（このプロセスで点検中なら何もしない）。"""
    with _run_lock:
        if _running["flag"]:
            return
        _running["flag"] = True
    try:
        with Session(db.engine) as s:
            _ensure_rows(s)
            from ops import usage, weekly
            funcs = {"server": check_server, "db": check_db, "cloudinary": check_cloudinary,
                     "members": lambda s_: usage.collect(s_) + (True,),
                     "weekly_report": lambda s_: _job_result(weekly.run(s_))}
            for name in NAMES:
                if name == "weekly_report" and force:
                    continue  # 「今すぐ点検」では、週次報告は動かさない（送る時刻どおりにだけ送る）
                if not _claim(s, name, force):
                    continue
                try:
                    status, summary, ok = funcs[name](s)
                except Exception as e:  # noqa: BLE001
                    s.rollback()
                    status, summary, ok = "error", "点検に失敗しました（%s）" % type(e).__name__, False
                fails = _finish(s, name, status, summary, ok, count_fail=(status == "error"))
                if ok or status == "unavailable":
                    core.resolve_confirmed("check_failed", NAMES[name][1])
                if not ok and status == "error" and fails >= FAILS_FOR_ALERT:
                    core.record("check_failed", NAMES[name][1], None,
                                "%s：%d回続けて失敗（%s）" % (NAMES[name][1], fails, summary))
        thin_metrics(s)
    except Exception as e:  # noqa: BLE001
        logger.error("運営管理：点検の実行に失敗しました（%s）", type(e).__name__)
    finally:
        _running["flag"] = False


STALE_FACTOR = 3   # 最後に成功した点検が「間隔の3倍」より前なら、情報が古い（運営管理の画面と同じ基準）


def freshness(st, name, now=None):
    """点検の情報の鮮度。(状態, 古いか)。状態は ok / warning / critical / undetermined / unavailable / error /
    never / stale。最後に成功した点検が間隔の3倍より前なら stale（古い）。"""
    now = now or datetime.utcnow()
    if st is None:
        return "never", False
    status = st.status
    stale = bool(st.last_ok_at and st.last_ok_at < now - NAMES[name][0] * STALE_FACTOR)
    if stale and status in ("ok", "warning", "critical", "undetermined"):
        return "stale", True
    return status, stale


def _job_result(res):
    status, summary = res
    return status, summary, status != "error"


def run_due_checks_in_background(app):
    """/healthz から：返事を待たせないよう、裏で動かす。"""
    def work():
        with app.app_context():
            run_due_checks()
    if app.testing:
        work()
    else:
        threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------
# 記録・判定の道具
# ------------------------------------------------------------
def _save(s, source, values):
    now = datetime.utcnow()
    for k, v in values.items():
        s.add(OpsMetric(measured_at=now, source=source, key=k, value=None if v is None else float(v)))
    s.commit()


def series(key, since):
    """推移（古い順）：[(日時, 値), ...]"""
    rows = (OpsMetric.query.filter(OpsMetric.key == key, OpsMetric.measured_at >= since)
            .order_by(OpsMetric.measured_at.asc()).all())
    return [(r.measured_at, r.value) for r in rows if r.value is not None]


def _previous(s, key):
    row = (s.query(OpsMetric).filter(OpsMetric.key == key, OpsMetric.value.isnot(None))
           .order_by(OpsMetric.measured_at.desc(), OpsMetric.id.desc()).first())
    return row.value if row else None


def _level(pct, warn, crit):
    if pct is None:
        return None
    if pct >= crit:
        return "critical"
    if pct >= warn:
        return "warning"
    return "ok"


def _judge(kind, area, level, message):
    """基準を超えていれば記録（警告・緊急）、下回っていれば「解消を確認」。"""
    if level in ("warning", "critical"):
        core.record(kind, area, None, message, severity=level)
    elif level == "ok":
        core.resolve_confirmed(kind, area, message)


def mb(v):
    return "—" if v is None else "{:,.1f}MB".format(v / 1024 / 1024)


def estimate_days_to_limit(points, limit):
    """容量の推移（[(日時, バイト)]）から、上限に達するまでの日数を推定。推定できなければ None。"""
    if limit is None or len(points) < 2:
        return None
    t0 = points[0][0]
    span = (points[-1][0] - t0).total_seconds()
    if span < 24 * 3600:
        return None  # 1日分より短い推移では推定しない
    xs = [(p[0] - t0).total_seconds() / 86400 for p in points]
    ys = [p[1] for p in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den  # 1日あたりの増加（バイト）
    if slope <= 0:
        return None
    remain = limit - ys[-1]
    return max(remain / slope, 0)


# ------------------------------------------------------------
# 点検：データベース
# ------------------------------------------------------------
def db_size_bytes(s):
    dialect = s.get_bind().dialect.name
    if dialect == "postgresql":
        return s.execute(text("SELECT pg_database_size(current_database())")).scalar()
    if dialect == "sqlite":
        pc = s.execute(text("PRAGMA page_count")).scalar()
        ps = s.execute(text("PRAGMA page_size")).scalar()
        return pc * ps
    return None


def check_db(s):
    cfg = core.settings_dict(s)
    size = db_size_bytes(s)
    if size is None:
        return "unavailable", "このデータベースの種類では容量を取得できません", False
    prev = _previous(s, "db_bytes")
    limit = cfg["db_limit_mb"] * 1024 * 1024 if cfg.get("db_limit_mb") else None
    pct = (size / limit * 100.0) if limit else None
    _save(s, "db", {"db_bytes": size, "db_limit_bytes": limit, "db_pct": pct})
    growth = None if prev is None else size - prev
    pts = series("db_bytes", datetime.utcnow() - timedelta(days=7))
    days = estimate_days_to_limit(pts, limit)
    parts = ["使用量と上限：%s ／ %s" % (mb(size), mb(limit) if limit else "上限が未設定"),
             "使用率：%s" % ("%.1f%%" % pct if pct is not None else "上限が未設定のため計算できません"),
             "増加状況：前回の点検から %s%s" % ("—" if growth is None else ("+" if growth >= 0 else "") + mb(growth),
                                       ("、このままの増え方だと約%d日で上限（推定）" % days) if days is not None else "")]
    message = " ｜ ".join(parts)
    level = _level(pct, cfg["usage_warn_pct"], cfg["usage_crit_pct"])
    _judge("db_capacity", "", level, message)
    if level is None:
        return "undetermined", "使用量 %s（上限が未設定のため、使用率による判定ができません。運営管理の設定で上限を入れてください）" % mb(size), True
    return level, message, True


# ------------------------------------------------------------
# 点検：Cloudinary
# ------------------------------------------------------------
def cloudinary_configured():
    return all(os.environ.get(k) for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"))


def fetch_cloudinary_usage():
    import cloudinary.api
    return cloudinary.api.usage()


def check_cloudinary(s):
    if not cloudinary_configured():
        return "unavailable", "Cloudinary の設定（環境変数）が無いため、取得できません", False
    cfg = core.settings_dict(s)
    try:
        u = fetch_cloudinary_usage()
    except Exception as e:  # noqa: BLE001
        return "error", "Cloudinary の利用量を取得できませんでした（%s）" % type(e).__name__, False
    credits = u.get("credits") or {}
    storage = (u.get("storage") or {}).get("usage")
    bandwidth = (u.get("bandwidth") or {}).get("usage")
    used = credits.get("usage")
    limit = cfg.get("cloudinary_credit_limit") or credits.get("limit")
    pct = None
    if used is not None and limit:
        pct = used / limit * 100.0
    elif credits.get("used_percent") is not None:
        pct = credits.get("used_percent")
    prev = _previous(s, "cld_credits_used")
    _save(s, "cloudinary", {"cld_storage_bytes": storage, "cld_bandwidth_bytes": bandwidth,
                            "cld_credits_used": used, "cld_credits_limit": limit, "cld_credits_pct": pct})
    growth = None if (prev is None or used is None) else used - prev
    parts = ["使用量と上限：%s クレジット ／ %s" % ("取得できません" if used is None else "%.2f" % used,
                                            "取得できません" if not limit else "%.2f クレジット" % limit),
             "使用率：%s" % ("取得できません" if pct is None else "%.1f%%" % pct),
             "保存容量：%s　配信量（今月）：%s" % ("取得できません" if storage is None else mb(storage),
                                          "取得できません" if bandwidth is None else mb(bandwidth)),
             "増加状況：前回の点検から %s" % ("—" if growth is None else "%+.2f クレジット" % growth)]
    message = " ｜ ".join(parts)
    level = _level(pct, cfg["usage_warn_pct"], cfg["usage_crit_pct"])
    _judge("cloudinary_usage", "", level, message)
    if level is None:
        return "undetermined", message + "（上限・使用率が取得できないため、判定できません）", True
    return level, message, True


# ------------------------------------------------------------
# 点検：サーバーの負荷
# ------------------------------------------------------------
def check_server(s):
    cfg = core.settings_dict(s)
    used, limit, how = container_memory()
    rss = process_rss()
    mem_pct = (used / limit * 100.0) if (used is not None and limit) else None
    cpu = container_cpu_pct()
    stats = _take_request_stats()
    durations = sorted(stats["durations"])
    p95 = durations[int(len(durations) * 0.95) - 1] if len(durations) >= 1 else None
    avg = (sum(durations) / len(durations)) if durations else None
    _save(s, "server", {"mem_used_bytes": used, "mem_limit_bytes": limit, "mem_pct": mem_pct,
                        "proc_rss_bytes": rss, "cpu_pct": cpu, "req_count": stats["count"],
                        "req_5xx": stats["errors5xx"], "resp_p95_ms": p95, "resp_avg_ms": avg})
    levels = []
    # メモリ
    mlevel = _level(mem_pct, cfg["mem_warn_pct"], cfg["mem_crit_pct"])
    _judge("memory_high", "", mlevel,
           "使用量と上限：%s ／ %s（コンテナ全体の簡易測定）" % (mb(used), mb(limit) if limit else "取得できません")
           + " ｜ 使用率：%s" % ("取得できません" if mem_pct is None else "%.1f%%" % mem_pct)
           + " ｜ 増加状況：このプロセスだけのメモリ %s（参考）" % mb(rss))
    levels.append(mlevel)
    # CPU（3回続けて）
    recent = [v for _, v in series("cpu_pct", datetime.utcnow() - timedelta(minutes=5 * CPU_SUSTAIN + 3))][-CPU_SUSTAIN:]
    clevel = None
    if cpu is not None and len(recent) >= CPU_SUSTAIN:
        lows = min(recent)
        clevel = _level(lows, cfg["cpu_warn_pct"], cfg["cpu_crit_pct"])
        _judge("cpu_high", "", clevel,
               "使用量と上限：直近%d回の点検のCPU使用率 %s（コンテナ全体の5分平均の簡易測定）" %
               (CPU_SUSTAIN, "・".join("%.0f%%" % v for v in recent))
               + " ｜ 使用率：%.1f%%（最も低い回）" % lows + " ｜ 増加状況：約%d分間続いています" % (5 * CPU_SUSTAIN))
    levels.append(clevel)
    # 応答時間
    rlevel = None
    if p95 is not None and len(durations) >= MIN_SAMPLES_FOR_RESP:
        rlevel = _level(p95, cfg["resp_warn_ms"], cfg["resp_crit_ms"])
        _judge("slow_response", "", rlevel,
               "使用量と上限：応答時間（遅いほうから5%%）%.0fミリ秒 ／ 基準 警告%dミリ秒・緊急%dミリ秒" %
               (p95, cfg["resp_warn_ms"], cfg["resp_crit_ms"])
               + " ｜ 使用率：平均 %.0fミリ秒（%d件）" % (avg, len(durations))
               + " ｜ 増加状況：直近5分間（このプロセスで数えた分）")
    levels.append(rlevel)
    # アクセスの急増（ふだん＝過去7日の中央値）
    hist = [v for _, v in series("req_count", datetime.utcnow() - timedelta(days=7))][:-1]
    base = statistics.median(hist) if len(hist) >= 12 else None
    slevel = "ok"
    if base is not None and stats["count"] >= cfg["spike_min_requests"] and stats["count"] >= cfg["spike_factor"] * max(base, 1):
        slevel = "warning"
    if base is not None:
        _judge("request_spike", "", slevel,
               "使用量と上限：直近5分間のアクセス %d件 ／ ふだん（過去7日の中央値）%d件" % (stats["count"], base)
               + " ｜ 使用率：ふだんの約%.1f倍" % (stats["count"] / max(base, 1))
               + " ｜ 増加状況：基準は ふだんの%d倍以上 かつ %d件以上" % (cfg["spike_factor"], cfg["spike_min_requests"]))
    levels.append(slevel if base is not None else None)

    if mem_pct is not None:
        mem_text = "%.0f%%（%s）" % (mem_pct, mb(used))
    elif used is not None:
        mem_text = "%s（上限は取得不能のため使用率なし）" % mb(used)
    else:
        mem_text = "取得不能"
    summary = "メモリ %s・CPU %s・アクセス %d件/5分・応答（遅いほうから5%%）%s" % (
        mem_text,
        "取得不能" if cpu is None else "%.0f%%" % cpu,
        stats["count"],
        "—" if p95 is None else "%.0fミリ秒" % p95)
    missing = []
    if mem_pct is None:
        missing.append("メモリの使用率（上限が取得できない）")
    if clevel is None:
        missing.append("CPU（%d回分の記録がまだない、または取得できない）" % CPU_SUSTAIN)
    if "critical" in levels:
        worst = "critical"
    elif "warning" in levels:
        worst = "warning"
    elif missing:
        worst = "undetermined"
    else:
        worst = "ok"
    if missing:
        summary += "（判定できない項目：%s）" % "・".join(missing)
    if p95 is not None and len(durations) < MIN_SAMPLES_FOR_RESP:
        summary += "（応答時間はアクセスが%d件未満のため判定対象外）" % MIN_SAMPLES_FOR_RESP
    return worst, summary, True


# ------------------------------------------------------------
# 監視記録の整理（容量を圧迫しないように）
# ------------------------------------------------------------
# サーバー負荷を1日1件にまとめるときの方法（件数は合計、それ以外はその日の最大値）
_SUM_KEYS = ("req_count", "req_5xx")


def _aggregate_server_days(s, before):
    """7日より古いサーバー負荷の詳しい記録を、項目ごと・日ごと（日本時間）に1件へまとめる。"""
    rows = (s.query(OpsMetric).filter(OpsMetric.source == "server", OpsMetric.measured_at < before)
            .order_by(OpsMetric.measured_at.asc()).limit(20000).all())
    if not rows:
        return
    groups = {}
    for r in rows:
        day = (r.measured_at + timedelta(hours=9)).date()
        groups.setdefault((r.key, day), []).append(r)
    for (key, day), items in groups.items():
        vals = [r.value for r in items if r.value is not None]
        if vals:
            value = sum(vals) if key in _SUM_KEYS else max(vals)
        else:
            value = None
        # その日の正午（日本時間）の時刻で1件にする。source を server_day にして、二度まとめないようにする
        at = datetime(day.year, day.month, day.day, 3, 0, 0)
        s.add(OpsMetric(measured_at=at, source="server_day", key=key, value=value))
        for r in items:
            s.delete(r)
    s.flush()


def thin_metrics(s):
    now = datetime.utcnow()
    # サーバー負荷：7日間は詳しく、それより古いものは1日1件にまとめる
    # 日の途中で分かれないよう、日本時間の日の区切り（0時）で切る
    jst_day = (now + timedelta(hours=9) - timedelta(days=SERVER_KEEP_DAYS)).date()
    boundary = datetime(jst_day.year, jst_day.month, jst_day.day) - timedelta(hours=9)
    _aggregate_server_days(s, boundary)
    # 400日より古い記録は、すべて削除
    s.query(OpsMetric).filter(OpsMetric.measured_at < now - timedelta(days=METRIC_KEEP_DAYS)).delete(synchronize_session=False)
    # 容量（データベース・Cloudinary）：30日間は詳しく、それより古いものは1日1件（その日の最初の1件）だけ残す
    old = now - timedelta(days=CAPACITY_DETAIL_DAYS)
    keep = (s.query(func.min(OpsMetric.id))
            .filter(OpsMetric.source.in_(("db", "cloudinary")), OpsMetric.measured_at < old)
            .group_by(OpsMetric.key, func.date(OpsMetric.measured_at)))
    s.query(OpsMetric).filter(OpsMetric.source.in_(("db", "cloudinary")), OpsMetric.measured_at < old,
                              ~OpsMetric.id.in_(keep.scalar_subquery())).delete(synchronize_session=False)
    s.commit()
