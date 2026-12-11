"""
ops/views.py ── 運営管理の画面（/admin/ops）
------------------------------------------------------------
既存の管理者ログイン（admin.py の admin_required）で守る。一般会員は入れない。
  ・未解消の警告／過去の警告（発生日時・回数・緊急度・状態・メール送信状況）
  ・警告メールの送信記録と、最後に送信に成功した日時
  ・通知先と警告基準の設定、テスト送信、手動で「解消済み」にする
  ・会員・利用状況（運営管理③：数字とグラフ）、週1回の運営状況報告の設定と見本
"""

from datetime import datetime, timedelta

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from markupsafe import Markup
from sqlalchemy.exc import SQLAlchemyError

import feedback_notify
from admin import admin_required, current_admin
from extensions import db
from ops import catalog, core, monitor, usage, weekly
from ops.models import OpsAlert, OpsCheckState, OpsMailLog, OpsMetric

ops_admin_bp = Blueprint("ops_admin", __name__, url_prefix="/admin/ops")

SETTING_LABELS = [
    ("error_threshold", "通常のエラー：何件で警告にするか", "件"),
    ("error_window_minutes", "通常のエラー：何分間のうちに", "分"),
    ("daily_mail_limit", "通常の警告メール：24時間の上限", "通"),
    ("critical_daily_mail_limit", "緊急の警告メール：24時間の上限（別枠）", "通"),
    ("resend_hours_warning", "続いている警告の再通知の間隔", "時間"),
    ("resend_hours_critical", "続いている緊急の再通知の間隔", "時間"),
    ("resolve_minutes", "この時間、新しい発生が無ければ「解消（新たな検知なし）」", "分"),
]

# 運営管理②（容量・負荷）の設定
CAPACITY_LABELS = [
    ("db_limit_mb", "データベースの契約上の容量上限（空なら使用率を出しません）", "MB"),
    ("cloudinary_credit_limit", "Cloudinary の月のクレジット上限（空なら Cloudinary から取得した値）", "クレジット"),
    ("usage_warn_pct", "容量・利用量：警告", "%以上"),
    ("usage_crit_pct", "容量・利用量：緊急", "%以上"),
    ("mem_warn_pct", "メモリ使用率：警告", "%以上"),
    ("mem_crit_pct", "メモリ使用率：緊急", "%以上"),
    ("cpu_warn_pct", "CPU使用率：警告（3回続けて＝約15分）", "%以上"),
    ("cpu_crit_pct", "CPU使用率：緊急（3回続けて＝約15分）", "%以上"),
    ("resp_warn_ms", "応答時間（遅いほうから5%）：警告", "ミリ秒以上"),
    ("resp_crit_ms", "応答時間（遅いほうから5%）：緊急", "ミリ秒以上"),
    ("spike_factor", "アクセス急増：ふだん（過去7日の中央値）の何倍で警告", "倍"),
    ("spike_min_requests", "アクセス急増：5分あたりこの件数未満は対象外", "件"),
]

# 判定（監視している対象の状態）
STATUS_LABELS = {
    "ok": ("正常", "ok"), "warning": ("警告", "warning"), "critical": ("緊急", "critical"),
    "undetermined": ("判定不能", "info"), "unavailable": ("判定不能", "info"), "error": ("判定不能", "critical"),
    "never": ("未点検", "info"), "stale": ("点検が古い", "warning"),
}
# 点検そのもの（取りに行けたか）。対象が正常かどうかとは別
CHECK_RESULT = {
    "ok": "成功", "warning": "成功", "critical": "成功", "undetermined": "成功（ただし判定に必要な情報が足りません）",
    "unavailable": "実行できません（設定が無いため）", "error": "失敗", "never": "まだ実行していません",
}


def _spark(points, unit_fmt):
    """推移の小さな線グラフ（SVG）。点が2つ未満なら「まだ推移がありません」。"""
    vals = [v for _, v in points if v is not None]
    if len(vals) < 2:
        return Markup('<span class="muted">まだ推移がありません（点検が2回以上必要です）</span>')
    w, h = 260, 44
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    step = w / (len(vals) - 1)
    pts = " ".join("%.1f,%.1f" % (i * step, h - 4 - (v - lo) / rng * (h - 8)) for i, v in enumerate(vals))
    first, last = points[0][0], points[-1][0]
    return Markup(
        '<svg width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label="推移">'
        '<polyline fill="none" stroke="#d94f7d" stroke-width="2" points="%s"/></svg>'
        '<div class="muted" style="font-size:12px;">%s 〜 %s　最小 %s ／ 最大 %s</div>'
        % (w, h, w, h, pts, core.jst(first), core.jst(last), unit_fmt(lo), unit_fmt(hi)))


def _latest(key):
    row = (OpsMetric.query.filter(OpsMetric.key == key)
           .order_by(OpsMetric.measured_at.desc(), OpsMetric.id.desc()).first())
    return row.value if row else None


def _capacity_view():
    now = datetime.utcnow()
    states = {r.name: r for r in OpsCheckState.query.all()}
    out = []
    for name, (interval, label) in monitor.CHECKS.items():
        st = states.get(name)
        status = st.status if st else "never"
        key, _ = monitor.freshness(st, name, now)   # 週次報告メールと同じ基準
        stale = key == "stale"
        text, css = STATUS_LABELS.get(key, (key, "info"))
        check_result = CHECK_RESULT.get(status, status)
        out.append({
            "name": name, "label": label, "status_text": text, "css": css, "check_result": check_result,
            "summary": st.summary if st else "まだ点検していません",
            "last_finished": core.jst(st.last_finished_at) if st else "—",
            "last_ok": core.jst(st.last_ok_at) if st else "—",
            "interval": "5分ごと" if name == "server" else "1時間ごと",
            "fails": st.consecutive_failures if st else 0,
            "stale": stale,
        })
    mbf = lambda v: monitor.mb(v)
    pct = lambda v: "%.0f%%" % v
    trends = {
        "db": _spark(monitor.series("db_bytes", now - timedelta(days=30)), mbf),
        "cloudinary": _spark(monitor.series("cld_credits_used", now - timedelta(days=30)), lambda v: "%.2f" % v),
        "mem": _spark(monitor.series("mem_pct", now - timedelta(hours=24)), pct),
        "cpu": _spark(monitor.series("cpu_pct", now - timedelta(hours=24)), pct),
        "req": _spark(monitor.series("req_count", now - timedelta(hours=24)), lambda v: "%d件" % v),
        "resp": _spark(monitor.series("resp_p95_ms", now - timedelta(hours=24)), lambda v: "%.0fms" % v),
    }
    db_pts = monitor.series("db_bytes", now - timedelta(days=7))
    limit = _latest("db_limit_bytes")
    days = monitor.estimate_days_to_limit(db_pts, limit)
    latest = {k: _latest(k) for k in ["db_bytes", "db_limit_bytes", "db_pct", "cld_storage_bytes", "cld_bandwidth_bytes",
                                      "cld_credits_used", "cld_credits_limit", "cld_credits_pct", "mem_used_bytes",
                                      "mem_limit_bytes", "mem_pct", "proc_rss_bytes", "cpu_pct", "req_count",
                                      "resp_p95_ms", "resp_avg_ms"]}
    prev_db = (OpsMetric.query.filter(OpsMetric.key == "db_bytes").order_by(OpsMetric.measured_at.desc(), OpsMetric.id.desc())
               .offset(1).first())
    growth = (latest["db_bytes"] - prev_db.value) if (prev_db and latest["db_bytes"] is not None and prev_db.value is not None) else None
    return {"checks": out, "trends": trends, "latest": latest, "days_to_limit": days, "db_growth": growth}


# ------------------------------------------------------------
# 運営管理③：会員・利用状況
# ------------------------------------------------------------
COLORS = {"all": "#d94f7d", "web": "#4a7fc1", "app": "#2f9e6e", "signups": "#2f9e6e",
          "withdraw_started": "#e0a030", "purged": "#b03a5b", "members": "#d94f7d"}


def _chart(labels, series, kind="line", w=640, h=150):
    """数字の推移のグラフ（SVG）。値が None の日は「記録なし」として線を切る・棒を出さない。"""
    vals = [v for s in series for v in s["values"] if v is not None]
    if not vals:
        return Markup('<p class="muted">まだ記録がありません（集計は1時間ごとです）。</p>')
    top = max(int(-(-max(vals) // 1)), 2)   # 人数なので整数に切り上げ
    top += top % 2                          # 目盛りの真ん中も整数になるように
    left, bottom, right, topm = 34, 22, 8, 10
    pw, ph = w - left - right, h - bottom - topm
    n = len(labels)
    xs = [left + (pw * (i + 0.5) / n) for i in range(n)]
    y = lambda v: topm + ph - (v / top) * ph
    parts = ['<svg viewBox="0 0 %d %d" width="100%%" style="max-width:%dpx;height:auto;" role="img">' % (w, h, w)]
    for frac in (0, 0.5, 1):
        yy = topm + ph - frac * ph
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#f0dfe8"/>' % (left, w - right, yy, yy))
        parts.append('<text x="%d" y="%.1f" font-size="10" fill="#999" text-anchor="end">%s</text>' % (
            left - 4, yy + 3, "%d" % (top * frac)))
    if kind == "bar":
        group = pw / n * 0.8
        bw = group / max(len(series), 1)
        for si, s in enumerate(series):
            for i, v in enumerate(s["values"]):
                if v is None:
                    continue
                x0 = xs[i] - group / 2 + si * bw
                parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"><title>%s %s：%s</title></rect>' % (
                    x0, y(v), max(bw - 0.5, 0.5), topm + ph - y(v), s["color"], labels[i], s["name"], int(v)))
    else:
        for s in series:
            seg = []
            for i, v in enumerate(s["values"]):
                if v is None:
                    if len(seg) > 1:
                        parts.append('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (s["color"], " ".join(seg)))
                    seg = []
                    continue
                seg.append("%.1f,%.1f" % (xs[i], y(v)))
                parts.append('<circle cx="%.1f" cy="%.1f" r="2.2" fill="%s"><title>%s %s：%s</title></circle>' % (
                    xs[i], y(v), s["color"], labels[i], s["name"], int(v)))
            if len(seg) > 1:
                parts.append('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (s["color"], " ".join(seg)))
    for i in sorted({0, n // 2, n - 1}):
        parts.append('<text x="%.1f" y="%d" font-size="10" fill="#999" text-anchor="middle">%s</text>' % (xs[i], h - 6, labels[i]))
    parts.append("</svg>")
    legend = "".join('<span style="margin-right:12px;font-size:12px;"><span style="display:inline-block;width:10px;height:10px;'
                     'background:%s;border-radius:2px;margin-right:4px;"></span>%s</span>' % (s["color"], s["name"]) for s in series)
    return Markup("".join(parts) + '<div>' + legend + '</div>')


def _members_view():
    now = datetime.utcnow()
    today = usage.today_jst(now)
    s = db.session
    started = usage.stats_started(s)
    cur = usage.current_counts(s)
    lo, hi = usage.day_bounds(today)
    today_events = usage.event_counts(s, lo, hi)
    today_active = usage.period_active(s, "day", today, today, today)
    recent = usage.recent_active(s, now)

    # 日別（直近30日）
    days = [today - timedelta(days=i) for i in range(29, -1, -1)]
    d0 = days[0]
    m = {k: usage.stat_map(s, "day", k, d0, today) for k in ("signups", "withdraw_started", "purged", "members_total")}
    act = {dim: usage.stat_map(s, "day", "active_users", d0, today, dim) for dim in ("", "web", "app")}
    # 今日の分は、その場で数えた値にする（集計は1時間ごとのため）
    recorded_today = started is not None
    if recorded_today:
        for k in ("signups", "withdraw_started", "purged"):
            m[k][today] = today_events[k]
        m["members_total"][today] = cur["members_total"]
        for dim in ("", "web", "app"):
            act[dim][today] = today_active[dim]
    daily = []
    for d in days:
        daily.append({"day": d, "label": "%d/%d" % (d.month, d.day),
                      "recorded": d in m["signups"],
                      "signups": m["signups"].get(d), "withdraw_started": m["withdraw_started"].get(d),
                      "purged": m["purged"].get(d), "members_total": m["members_total"].get(d),
                      "active": act[""].get(d), "web": act["web"].get(d), "app": act["app"].get(d)})

    # 会員数の推移（直近90日）
    mdays = [today - timedelta(days=i) for i in range(89, -1, -1)]
    mt = usage.stat_map(s, "day", "members_total", mdays[0], today)
    if recorded_today:
        mt[today] = cur["members_total"]

    # 月別（直近12か月）
    months = []
    mm = usage.month_start(today)
    for _ in range(12):
        months.append(mm)
        mm = usage.month_start(mm - timedelta(days=1))
    months.reverse()
    mon = {k: usage.stat_map(s, "month", k, months[0], months[-1]) for k in ("signups", "withdraw_started", "purged", "recorded_days")}
    mact = {dim: usage.stat_map(s, "month", "active_users", months[0], months[-1], dim) for dim in ("", "web", "app")}
    monthly = []
    for mo in months:
        nm = usage.next_month(mo)
        full = (nm - mo).days if nm <= today else (today - mo).days + 1
        rec = mon["recorded_days"].get(mo)
        monthly.append({"label": "%d年%d月" % (mo.year, mo.month), "short": "%d月" % mo.month,
                        "recorded": rec is not None,
                        "partial": rec is not None and rec < full, "recorded_days": int(rec or 0),
                        "signups": mon["signups"].get(mo), "withdraw_started": mon["withdraw_started"].get(mo),
                        "purged": mon["purged"].get(mo),
                        "active": mact[""].get(mo), "web": mact["web"].get(mo), "app": mact["app"].get(mo)})

    # 週別（月曜〜日曜・直近8週）。週次報告メールと同じ集計値を使う
    weeks = [usage.week_start(today) - timedelta(days=7 * i) for i in range(7, -1, -1)]
    wk = {k: usage.stat_map(s, "week", k, weeks[0], weeks[-1]) for k in ("signups", "withdraw_started", "purged", "recorded_days")}
    wact = {dim: usage.stat_map(s, "week", "active_users", weeks[0], weeks[-1], dim) for dim in ("", "web", "app")}
    weekly_rows = []
    for ws in weeks:
        we = ws + timedelta(days=6)
        full = 7 if we < today else (today - ws).days + 1
        rec = wk["recorded_days"].get(ws)
        weekly_rows.append({"label": "%d/%d〜%d/%d" % (ws.month, ws.day, we.month, we.day),
                            "recorded": rec is not None, "partial": rec is not None and rec < full,
                            "current": we >= today, "recorded_days": int(rec or 0),
                            "signups": wk["signups"].get(ws), "withdraw_started": wk["withdraw_started"].get(ws),
                            "purged": wk["purged"].get(ws),
                            "active": wact[""].get(ws), "web": wact["web"].get(ws), "app": wact["app"].get(ws)})

    labels = [x["label"] for x in daily]
    charts = {
        "members": _chart(["%d/%d" % (d.month, d.day) for d in mdays],
                          [{"name": "会員数", "color": COLORS["members"], "values": [mt.get(d) for d in mdays]}]),
        "active": _chart(labels, [
            {"name": "利用者（全体）", "color": COLORS["all"], "values": [x["active"] for x in daily]},
            {"name": "Web版", "color": COLORS["web"], "values": [x["web"] for x in daily]},
            {"name": "アプリ版", "color": COLORS["app"], "values": [x["app"] for x in daily]}]),
        "flow": _chart(labels, [
            {"name": "新規登録", "color": COLORS["signups"], "values": [x["signups"] for x in daily]},
            {"name": "退会手続き", "color": COLORS["withdraw_started"], "values": [x["withdraw_started"] for x in daily]},
            {"name": "完全退会", "color": COLORS["purged"], "values": [x["purged"] for x in daily]}], kind="bar"),
        "monthly_active": _chart([x["short"] for x in monthly], [
            {"name": "利用者（全体）", "color": COLORS["all"], "values": [x["active"] for x in monthly]},
            {"name": "Web版", "color": COLORS["web"], "values": [x["web"] for x in monthly]},
            {"name": "アプリ版", "color": COLORS["app"], "values": [x["app"] for x in monthly]}], kind="bar"),
    }
    st = db.session.get(OpsCheckState, "members")
    wk = db.session.get(OpsCheckState, "weekly_report")
    cfg = core.settings_dict()
    sched, wstart, wend = weekly.due_period(cfg, now)
    next_sched = sched + timedelta(days=7)
    last_weekly = (OpsMailLog.query.filter_by(mail_kind="weekly")
                   .order_by(OpsMailLog.sent_at.desc(), OpsMailLog.id.desc()).first())
    return {"started": started, "cur": cur, "today": today_events, "today_active": today_active, "recent": recent,
            "recent_minutes": usage.RECENT_MINUTES, "daily": list(reversed(daily)), "monthly": list(reversed(monthly)),
            "weekly": list(reversed(weekly_rows)),
            "charts": charts, "state": st, "weekly_state": wk, "next_weekly": next_sched,
            "last_weekly": last_weekly, "weekdays": weekly.WEEKDAYS}


def _page(form=None):
    core.sweep()
    try:
        open_alerts = OpsAlert.query.filter_by(status="open").order_by(OpsAlert.last_at.desc()).all()
        history = (OpsAlert.query.filter_by(status="resolved")
                   .order_by(OpsAlert.resolved_at.desc()).limit(100).all())
        mails = OpsMailLog.query.order_by(OpsMailLog.sent_at.desc(), OpsMailLog.id.desc()).limit(50).all()
        last_ok = (OpsMailLog.query.filter_by(status="sent")
                   .order_by(OpsMailLog.sent_at.desc(), OpsMailLog.id.desc()).first())
        settings = core.settings_dict()
        ready = True
    except SQLAlchemyError:
        db.session.rollback()
        open_alerts, history, mails, last_ok, settings, ready = [], [], [], None, dict(core.DEFAULTS), False
    try:
        capacity = _capacity_view() if ready else None
    except SQLAlchemyError:
        db.session.rollback()
        capacity = None  # 運営管理②の表がまだ無い（flask db upgrade 前）
    try:
        members = _members_view() if ready else None
    except SQLAlchemyError:
        db.session.rollback()
        members = None  # 運営管理③の表がまだ無い（flask db upgrade 前）
    return render_template(
        "admin/ops.html",
        members=members,
        admin=current_admin(),
        ready=ready,
        open_alerts=open_alerts,
        history=history,
        mails=mails,
        last_ok=last_ok,
        form=form or settings,
        setting_labels=SETTING_LABELS,
        capacity_labels=CAPACITY_LABELS,
        capacity=capacity,
        mb=monitor.mb,
        fallback_email=feedback_notify.settings_view().get("email") if ready else "",
        mail_ok=feedback_notify.mail_configured(),
        mail_allowed=core.mail_allowed(),
        env=core.env_label(),
        jst=core.jst,
        sev_label=catalog.SEVERITY_LABELS,
        title_of=lambda kind: catalog.info(kind)["title"],
        system_of=lambda kind: catalog.info(kind)["system"],
        how_of=lambda kind: catalog.info(kind).get("resolve", "quiet"),
    )


@ops_admin_bp.route("", methods=["GET"])
@ops_admin_bp.route("/", methods=["GET"])
@admin_required
def index():
    return _page()


@ops_admin_bp.route("/settings", methods=["POST"])
@admin_required
def save_settings():
    form = {k: request.form.get(k, "") for k in list(core.DEFAULTS)}
    try:
        err = core.save_settings(request.form)
    except SQLAlchemyError:
        db.session.rollback()
        err = "保存に失敗しました。もう一度お試しください。"
    if err:
        flash(err)
        return _page(form=form), 400
    flash("運営管理の設定を保存しました。")
    return redirect(url_for("ops_admin.index"))


@ops_admin_bp.route("/check-now", methods=["POST"])
@admin_required
def check_now():
    """「今すぐ点検」（時間が来ていなくても動かす。Cloudinary は10分に1回まで。点検中なら動かさない）。"""
    monitor.run_due_checks(force=True)
    flash("点検しました（Cloudinary は、API の回数制限のため10分に1回までです）。")
    return redirect(url_for("ops_admin.index"))


@ops_admin_bp.route("/weekly-preview", methods=["GET"])
@admin_required
def weekly_preview():
    """週次報告メールの見本（いまの数字で作る。送らない）。"""
    subject, body = weekly.preview()
    text = "※これは見本です（送信はしていません）。\n\n件名：%s\n\n%s" % (subject, body)
    return Response(text, mimetype="text/plain; charset=utf-8")


@ops_admin_bp.route("/test", methods=["POST"])
@admin_required
def test_mail():
    ok, msg = core.send_test_mail()
    flash(msg)
    return redirect(url_for("ops_admin.index"))


@ops_admin_bp.route("/alerts/<int:alert_id>/resolve", methods=["POST"])
@admin_required
def resolve(alert_id):
    if core.resolve_manually(alert_id):
        flash("警告 #%d を「解消済み」にしました。" % alert_id)
    return redirect(url_for("ops_admin.index"))
