"""
ops/usage.py ── 運営管理③：会員数・利用状況
------------------------------------------------------------
■ 利用の記録（member_usage_days）
  ・ログイン中の会員が画面やAPIを使ったら「その日に使った」と1行だけ記録する（1人・1日・利用元・サービスごと）
      Web版：ブラウザでログインしている会員（Flask-Login）
      アプリ版：/api/v1 をアプリの合言葉（トークン）で使った会員（g.member_id）
  ・書き込みを増やさないよう、同じ会員の「最後の利用時刻」の更新は2分に1回まで（プロセスの中で覚えておく）
  ・静的ファイル・/healthz・管理者の画面は数えない
  ・写真・操作内容・チャット本文・URL などは記録しない（会員ID・日付・利用元・時刻だけ）
  ・13か月（396日）より古い行は削除。完全退会した会員の行は、1時間ごとの集計のときに削除

■ 集計（ops_stats・個人を含まない）
  ・1時間ごとの点検（ops/monitor.py の "members"）で、日別・週別（月曜〜日曜）・月別の数を数えて残す
  ・利用者数 ＝「残っている個人の記録から数えた人数」＋「完全退会で記録を消した人の人数（active_removed）」
      完全退会した会員の記録を消す直前に、その人が使った日・週・月ごとに「消した人数」を1人ずつ足しておく。
      消した人は記録が1行も残らないので、残りの記録と重なることがなく、重複も取りこぼしもしない。
      （その人が誰かは残さない。残るのは期間ごとの人数だけ）
  ・数え直すのは直近の期間だけ。それより古い期間の数は、確定したものとして書き換えない
  ・登録・退会・完全退会の数は、今ある表（users・account_withdrawals・retired_member_ids）を数える
    （既存の会員管理・認証のファイルには手を入れない）
  ・集計を始めた日より前の分は作らない（推測で補わない）
  ・日の区切りは日本時間

■ 将来の拡張
  ・NOVA・デコラ：touch(会員ID, 利用元, service="nova") を呼ぶだけで、同じ表・同じ集計に入る
  ・有料会員数・チケットの購入/消費：ops_stats に項目名（key）を足すだけ（STAT_LABELS に名前を追加）
"""

import logging
import threading
import time
from datetime import date, datetime, timedelta

from flask import g, request
from sqlalchemy import distinct, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from extensions import db
from ops.models import MemberUsageDay, OpsStat

logger = logging.getLogger("ops")

RECORD_EVERY_SECONDS = 120      # 同じ会員の「最後の利用時刻」の更新は2分に1回まで
RECENT_MINUTES = 5              # 「直近5分間に利用した会員数」（目安）
USAGE_KEEP_DAYS = 396           # 個人単位の利用記録は13か月を目安に削除
MAX_BACKFILL_DAYS = 60          # 点検が止まっていた期間をさかのぼって数えるのは60日まで
SKIP_PREFIXES = ("/static", "/healthz", "/admin", "/favicon")
CLIENTS = ("web", "app")
DEFAULT_SERVICE = "mirror"

STAT_LABELS = {  # 項目名 → 画面・メールでの名前
    "signups": "新規登録者数",
    "withdraw_started": "退会手続きをした人数",
    "purged": "完全退会者数（30日の猶予の後に削除）",
    "active_users": "利用者数",
    "members_total": "会員数（その日の最後の集計の時点）",
    "withdrawing": "退会手続き中の人数",
    "purged_total": "完全退会者の累計（記録のある分）",
    "registered_total": "累計登録者数",
    # 将来（今回はまだ数えない）："paid_members"・"free_members"・"tickets_purchased"・"tickets_used"
}

_cache = {}
_cache_lock = threading.Lock()


# ------------------------------------------------------------
# 日付（日本時間）
# ------------------------------------------------------------
def jst_day_of(dt_utc):
    return (dt_utc + timedelta(hours=9)).date()


def today_jst(now=None):
    return jst_day_of(now or datetime.utcnow())


def day_bounds(d):
    """日本時間の d の0時〜翌0時を、UTC の (開始, 終了) で。"""
    start = datetime(d.year, d.month, d.day) - timedelta(hours=9)
    return start, start + timedelta(days=1)


def month_start(d):
    return date(d.year, d.month, 1)


def next_month(d):
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


# ------------------------------------------------------------
# 利用の記録
# ------------------------------------------------------------
def init_app(app):
    app.after_request(_after)


def _after(resp):
    try:
        path = request.path or ""
        if request.method == "OPTIONS" or path.startswith(SKIP_PREFIXES):
            return resp
        uid = g.get("member_id")
        client = "app"
        if uid is None:
            from flask_login import current_user
            if current_user and current_user.is_authenticated:
                uid = getattr(current_user, "id", None)
                client = "web"
        if uid is not None:
            touch(int(uid), client)
    except Exception as e:  # noqa: BLE001 ── 記録の失敗で、利用者の画面を止めない
        logger.warning("運営管理：利用の記録に失敗しました（%s）", type(e).__name__)
    return resp


def touch(user_id, client, service=DEFAULT_SERVICE, now=None):
    """会員が使ったことを記録する。実際にデータベースへ書いたら True。"""
    now = now or datetime.utcnow()
    day = jst_day_of(now)
    key = (user_id, client, service, day)
    t = time.time()
    with _cache_lock:
        last = _cache.get(key)
        if last is not None and t - last < RECORD_EVERY_SECONDS:
            return False
        _cache[key] = t
        if len(_cache) > 50000:  # 古い日の覚えを捨てる（メモリを使いすぎない）
            for k in [k for k in _cache if k[3] != day]:
                _cache.pop(k, None)
    pk = ((MemberUsageDay.day == day) & (MemberUsageDay.user_id == user_id)
          & (MemberUsageDay.client == client) & (MemberUsageDay.service == service))
    with Session(db.engine) as s:
        res = s.execute(update(MemberUsageDay).where(pk).values(last_at=now))
        if res.rowcount:
            s.commit()
            return True
        try:
            s.add(MemberUsageDay(day=day, user_id=user_id, client=client, service=service,
                                 first_at=now, last_at=now))
            s.commit()
        except IntegrityError:  # 別のプロセスが先に作った
            s.rollback()
            s.execute(update(MemberUsageDay).where(pk).values(last_at=now))
            s.commit()
    return True


def _forget_cache():
    with _cache_lock:
        _cache.clear()


# ------------------------------------------------------------
# 集計
# ------------------------------------------------------------
def week_start(d):
    """その日を含む週の月曜日。"""
    return d - timedelta(days=d.weekday())


def _put(s, period, start, key, value, dim=""):
    row = s.get(OpsStat, (period, start, key, dim))
    if row is None:
        s.add(OpsStat(period=period, start=start, key=key, dim=dim, value=value))
    else:
        row.value = value


def removed_counts(s, period, start):
    """その期間に使ってから完全退会し、個人の記録を消した人数。{内訳: 人数}"""
    rows = s.query(OpsStat.dim, OpsStat.value).filter(
        OpsStat.period == period, OpsStat.start == start, OpsStat.key == "active_removed").all()
    return {dim: int(v or 0) for dim, v in rows}


def period_active(s, period, start, lo_day, hi_day):
    """期間の利用者数（同じ人は1人）＝ 残っている記録から数えた人数 ＋ 記録を消した完全退会者の人数。"""
    out = active_counts(s, lo_day, hi_day)
    for dim, n in removed_counts(s, period, start).items():
        out[dim] = out.get(dim, 0) + n
    return out


def _models():
    from account_models import AccountWithdrawal
    from common.models import RetiredMemberId
    from models import User
    return User, AccountWithdrawal, RetiredMemberId


def current_counts(s):
    """今この時点の会員数（その場で数える）。"""
    User, AccountWithdrawal, RetiredMemberId = _models()
    users = s.query(func.count(User.id)).scalar() or 0
    withdrawing = s.query(func.count(AccountWithdrawal.id)).scalar() or 0
    purged_total = s.query(func.count(RetiredMemberId.user_id)).scalar() or 0
    return {
        "members_total": users - withdrawing,   # 退会手続き中の人は含めない
        "withdrawing": withdrawing,
        "purged_total": purged_total,           # 共通基盤（変更27）を入れてから記録されたもの
        "registered_total": users + purged_total,
    }


def active_counts(s, lo_day, hi_day):
    """lo_day〜hi_day（両端を含む）に使った会員の数（同じ人は1人）。{"": 全体, "web":…, "app":…, "service:mirror":…}"""
    base = s.query(func.count(distinct(MemberUsageDay.user_id))).filter(
        MemberUsageDay.day >= lo_day, MemberUsageDay.day <= hi_day)
    out = {"": base.scalar() or 0}
    for c in CLIENTS:
        out[c] = base.filter(MemberUsageDay.client == c).scalar() or 0
    for (svc,) in s.query(MemberUsageDay.service).filter(
            MemberUsageDay.day >= lo_day, MemberUsageDay.day <= hi_day).distinct().all():
        out["service:" + svc] = base.filter(MemberUsageDay.service == svc).scalar() or 0
    return out


def event_counts(s, lo, hi):
    """UTC の [lo, hi) の登録・退会手続き・完全退会の数。"""
    User, AccountWithdrawal, RetiredMemberId = _models()
    return {
        "signups": s.query(func.count(User.id)).filter(User.created_at >= lo, User.created_at < hi).scalar() or 0,
        "withdraw_started": s.query(func.count(AccountWithdrawal.id)).filter(
            AccountWithdrawal.withdrawn_at >= lo, AccountWithdrawal.withdrawn_at < hi).scalar() or 0,
        "purged": s.query(func.count(RetiredMemberId.user_id)).filter(
            RetiredMemberId.retired_at >= lo, RetiredMemberId.retired_at < hi).scalar() or 0,
    }


def stats_started(s):
    """集計を始めた日（まだなら None）。"""
    return s.query(func.min(OpsStat.start)).filter(OpsStat.period == "day",
                                                    OpsStat.key == "members_total").scalar()


def collect(s, now=None):
    """1時間ごと：日別・月別の集計を更新し、古い個人の利用記録を消す。(状態, 説明)"""
    now = now or datetime.utcnow()
    today = today_jst(now)
    last = s.query(func.max(OpsStat.start)).filter(OpsStat.period == "day",
                                                    OpsStat.key == "members_total").scalar()
    first_day = today if last is None else max(min(last, today), today - timedelta(days=MAX_BACKFILL_DAYS))
    # 先に、完全退会した会員の記録を「人数を足してから」消す（数え直しで人数が減らないように）
    removed = cleanup(s, now)
    d = first_day
    while d <= today:
        lo, hi = day_bounds(d)
        for k, v in event_counts(s, lo, hi).items():
            _put(s, "day", d, k, v)
        for dim, v in period_active(s, "day", d, d, d).items():
            _put(s, "day", d, "active_users", v, dim)
        d += timedelta(days=1)
    # その時点の会員数は「今日」の分だけ（過去の日の会員数は推測しない）
    cur = current_counts(s)
    for k, v in cur.items():
        _put(s, "day", today, k, v)
    s.flush()
    # 月別（さかのぼった日を含む月〜今月）
    m = month_start(first_day)
    while m <= today:
        nm = next_month(m)
        last_day = nm - timedelta(days=1)
        for k in ("signups", "withdraw_started", "purged"):
            total = s.query(func.sum(OpsStat.value)).filter(
                OpsStat.period == "day", OpsStat.key == k, OpsStat.dim == "",
                OpsStat.start >= m, OpsStat.start < nm).scalar()
            _put(s, "month", m, k, total or 0)
        recorded = s.query(func.count(OpsStat.start)).filter(
            OpsStat.period == "day", OpsStat.key == "signups", OpsStat.dim == "",
            OpsStat.start >= m, OpsStat.start < nm).scalar() or 0
        _put(s, "month", m, "recorded_days", recorded)
        for dim, v in period_active(s, "month", m, m, min(last_day, today)).items():
            _put(s, "month", m, "active_users", v, dim)
        m = nm
    # 週別（月曜〜日曜。さかのぼった日を含む週〜今週）
    w = week_start(first_day)
    while w <= today:
        nw = w + timedelta(days=7)
        _sum_period(s, "week", w, nw)
        for dim, v in period_active(s, "week", w, w, min(nw - timedelta(days=1), today)).items():
            _put(s, "week", w, "active_users", v, dim)
        w = nw
    s.commit()
    return "ok", "会員 %d人・本日の利用者 %d人（集計を更新しました%s）" % (
        cur["members_total"], period_active(s, "day", today, today, today)[""],
        "。古い利用記録 %d件を削除" % removed if removed else "")


def _sum_period(s, period, start, end):
    """日別の登録・退会の数を、週・月にまとめる（記録のある日の分だけ）。"""
    for k in ("signups", "withdraw_started", "purged"):
        total = s.query(func.sum(OpsStat.value)).filter(
            OpsStat.period == "day", OpsStat.key == k, OpsStat.dim == "",
            OpsStat.start >= start, OpsStat.start < end).scalar()
        _put(s, period, start, k, total or 0)
    recorded = s.query(func.count(OpsStat.start)).filter(
        OpsStat.period == "day", OpsStat.key == "signups", OpsStat.dim == "",
        OpsStat.start >= start, OpsStat.start < end).scalar() or 0
    _put(s, period, start, "recorded_days", recorded)


def cleanup(s, now=None):
    """13か月より古い利用記録と、完全退会した会員の利用記録を削除する。消した件数。
    完全退会した会員の記録は、消す前に「その人が使った日・週・月」ごとに人数（active_removed）を1人ずつ足す。
    人数を足すことと記録を消すことは、同じ書き込み（トランザクション）で行う（途中で止まっても、ずれない）。"""
    User, _, _ = _models()
    today = today_jst(now)
    # 13か月より古い記録：その期間の数は確定済み（数え直さない）なので、そのまま消す
    n = s.query(MemberUsageDay).filter(MemberUsageDay.day < today - timedelta(days=USAGE_KEEP_DAYS)).delete(
        synchronize_session=False)
    # 完全退会した会員の記録
    gone = s.query(MemberUsageDay.user_id, MemberUsageDay.day, MemberUsageDay.client, MemberUsageDay.service).filter(
        ~MemberUsageDay.user_id.in_(s.query(User.id))).all()
    if gone:
        per_user = {}
        for uid, day, client, svc in gone:
            keys = per_user.setdefault(uid, set())
            for period, start in (("day", day), ("week", week_start(day)), ("month", month_start(day))):
                for dim in ("", client, "service:" + svc):
                    keys.add((period, start, dim))
        add = {}
        for keys in per_user.values():   # 1人につき、期間・内訳ごとに1人
            for k in keys:
                add[k] = add.get(k, 0) + 1
        for (period, start, dim), cnt in add.items():
            row = s.get(OpsStat, (period, start, "active_removed", dim))
            if row is None:
                s.add(OpsStat(period=period, start=start, key="active_removed", dim=dim, value=cnt))
            else:
                row.value = (row.value or 0) + cnt
        n += s.query(MemberUsageDay).filter(~MemberUsageDay.user_id.in_(s.query(User.id))).delete(
            synchronize_session=False)
    s.commit()
    return n


def recent_active(s, now=None, minutes=RECENT_MINUTES):
    """直近 minutes 分に使った会員の数（目安。2分ごとの記録なので正確な同時接続数ではない）。"""
    now = now or datetime.utcnow()
    since = now - timedelta(minutes=minutes)
    return s.query(func.count(distinct(MemberUsageDay.user_id))).filter(
        MemberUsageDay.last_at >= since, MemberUsageDay.day >= jst_day_of(since)).scalar() or 0


# ------------------------------------------------------------
# 画面・メール用の読み出し
# ------------------------------------------------------------
def stat_map(s, period, key, lo, hi, dim=""):
    rows = s.query(OpsStat.start, OpsStat.value).filter(
        OpsStat.period == period, OpsStat.key == key, OpsStat.dim == dim,
        OpsStat.start >= lo, OpsStat.start <= hi).all()
    return {r[0]: r[1] for r in rows}


def sum_days(s, key, lo, hi):
    """lo〜hi の日別の値の合計と、記録のある日数。(合計 or None, 日数)"""
    m = stat_map(s, "day", key, lo, hi)
    if not m:
        return None, 0
    return int(sum(v or 0 for v in m.values())), len(m)
