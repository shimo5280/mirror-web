"""
ops/weekly.py ── 運営管理③：週1回の運営状況報告メール
------------------------------------------------------------
・既存の Gmail 送信（feedback_notify.send_mail）を使う。送り先は警告メールと同じ（運営管理の通知先）
・管理画面で「送る／送らない」「曜日」「時刻（日本時間）」を決める（最初は「送らない」）
・既存の定期点検（ops/monitor.py）の中で10分ごとに「送る時刻を過ぎたか」を確かめる
    ── 「点検中」の印（ops_check_state "weekly_report"）で、複数のプロセスが同時に送らない
    ── 送ったことは ops_mail_log（種類 weekly）に「対象の週」付きで残し、同じ週は二度と送らない
    ── 送信に失敗したときは、1時間あけて同じ週に3回まで送り直す
・検証環境・手元のパソコンでは送らない（警告メールと同じ mail_allowed()。さらに設定は環境ごとのデータベースにあり、最初は「送らない」）
・対象は「送る日より前の、いちばん最近の月曜〜日曜」（運営管理の画面の「週別の表」と同じ週・同じ集計値）
・データベース・Cloudinary・サーバーの数値には、最終測定日時（日本時間）を付ける。
  点検が止まっている・失敗しているなどで古い数値は「最新の情報ではありません」と書き、正常とは書かない
  （古いかどうかは、運営管理の画面と同じ基準：最後に成功した点検が点検の間隔の3倍より前）
"""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

import feedback_notify
from extensions import db
from ops import core, monitor, sanitize, usage
from ops.models import OpsAlert, OpsCheckState, OpsMailLog, OpsMetric

WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]
MAX_TRIES = 3
RETRY_AFTER = timedelta(hours=1)


def _d(d):
    return "%d年%d月%d日（%s）" % (d.year, d.month, d.day, WEEKDAYS[d.weekday()])


def due_period(cfg, now=None):
    """いちばん最近の「送る時刻」と、その報告の対象期間。(送る時刻（日本時間）, 開始日, 終了日)"""
    now_jst = (now or datetime.utcnow()) + timedelta(hours=9)
    wd, hour = int(cfg["weekly_report_weekday"]), int(cfg["weekly_report_hour"])
    back = (now_jst.weekday() - wd) % 7
    d = now_jst.date() - timedelta(days=back)
    sched = datetime(d.year, d.month, d.day, hour)
    if sched > now_jst:
        sched -= timedelta(days=7)
    # 送る日より前の、いちばん最近の日曜日まで（月曜〜日曜の週）
    end = sched.date() - timedelta(days=sched.weekday() + 1)
    return sched, end - timedelta(days=6), end


def period_key(start, end):
    return "対象 %s〜%s" % (start.isoformat(), end.isoformat())


# ------------------------------------------------------------
# 本文
# ------------------------------------------------------------
def _cmp(cur, prev, unit="人"):
    if cur is None:
        return "記録なし"
    if prev is None:
        return "%d%s（前週：記録なし）" % (cur, unit)
    diff = cur - prev
    return "%d%s（前週 %d%s → %s）" % (cur, unit, prev, unit, "変わらず" if diff == 0 else "%+d%s" % (diff, unit))


def _week_stat(s, key, start, dim=""):
    """週別の集計値（運営管理の画面の「週別の表」と同じもの）。(値 or None, 注記)"""
    v = usage.stat_map(s, "week", key, start, start, dim).get(start)
    if v is None:
        return None, ""
    days = usage.stat_map(s, "week", "recorded_days", start, start).get(start) or 0
    return int(v), ("" if days >= 7 else "　※記録のある%d日分だけ" % days)


def _when(dt):
    return "未取得" if dt is None else "%s（日本時間）" % core.jst(dt)


def _measured_at(s, keys):
    row = (s.query(OpsMetric).filter(OpsMetric.key.in_(keys), OpsMetric.value.isnot(None))
           .order_by(OpsMetric.measured_at.desc(), OpsMetric.id.desc()).first())
    return None if row is None else row.measured_at


def _state_lines(s, name, keys, now):
    """点検の状態・最終測定日時・古いかどうかの行。(行のリスト, 数値を載せてよいか, 古い／取れていないか)"""
    st = s.get(OpsCheckState, name)
    key, stale = monitor.freshness(st, name, now)
    measured = _measured_at(s, keys)
    label = {"ok": "正常", "warning": "警告", "critical": "緊急", "undetermined": "判定不能",
             "unavailable": "判定不能（点検できません）", "error": "判定不能（点検に失敗）",
             "never": "未取得", "stale": "判定不能（情報が古いため）"}.get(key, key)
    lines = ["　状態：%s" % label, "　最終測定：%s" % _when(measured)]
    if measured is None:
        return lines, False, True
    if stale or key in ("unavailable", "error"):
        reason = ("点検が止まっている可能性があります" if key == "stale"
                  else "直近の点検：%s" % ((st.summary if st else "") or "失敗"))
        lines.append("　※最新の情報ではありません（下の数値は最終測定の時点のものです。%s）" % reason)
        return lines, True, True
    return lines, True, False


def _metric_max(s, key, lo_utc, hi_utc):
    vals = [r[0] for r in s.query(OpsMetric.value).filter(
        OpsMetric.key == key, OpsMetric.value.isnot(None),
        OpsMetric.measured_at >= lo_utc, OpsMetric.measured_at < hi_utc).all()]
    return max(vals) if vals else None


def _latest(s, key):
    row = (s.query(OpsMetric).filter(OpsMetric.key == key)
           .order_by(OpsMetric.measured_at.desc(), OpsMetric.id.desc()).first())
    return None if row is None else row.value


def build_report(s, start, end, now=None):
    """(件名, 本文)"""
    now = now or datetime.utcnow()
    problems = []   # 情報が古い・取れていない項目
    cfg = core.settings_dict(s)
    env = core.env_label()
    p_start, p_end = start - timedelta(days=7), end - timedelta(days=7)
    lines = ["ミラーの1週間の運営状況です。",
             "対象：%s 〜 %s（日本時間）" % (_d(start), _d(end)),
             "環境：%s" % env, ""]

    # 会員数
    cur = usage.current_counts(s)
    prev_total = usage.stat_map(s, "day", "members_total", p_end, p_end).get(p_end)
    end_total = usage.stat_map(s, "day", "members_total", end, end).get(end)
    lines += ["■ 会員数（いまの時点）",
              "　現在の会員数：%d人" % cur["members_total"],
              "　　（対象週の終わり：%s ／ 前週の終わり：%s）" % (
                  "記録なし" if end_total is None else "%d人" % end_total,
                  "記録なし" if prev_total is None else "%d人" % prev_total),
              "　退会手続き中：%d人" % cur["withdrawing"],
              "　累計登録者数：%d人（完全退会した人を含む）" % cur["registered_total"], ""]

    # 登録・退会
    lines.append("■ この1週間の登録・退会（前週との比較）")
    for key, label in (("signups", "新規登録"), ("withdraw_started", "退会手続き"),
                       ("purged", "完全退会（30日の猶予の後に削除）")):
        c, note = _week_stat(s, key, start)
        p, _ = _week_stat(s, key, p_start)
        lines.append("　%s：%s%s" % (label, _cmp(c, p), note))
    lines.append("")

    # 利用者数（週別の集計値。完全退会した人の分も、消す前に数えた人数として含む）
    lines.append("■ この1週間の利用者数（同じ人が何回使っても1人と数えます）")
    cur_a, note = _week_stat(s, "active_users", start)
    if cur_a is None:
        lines.append("　記録なし（利用状況の集計を始める前の週です）")
    else:
        prev_a, _ = _week_stat(s, "active_users", p_start)
        web, _ = _week_stat(s, "active_users", start, "web")
        app_, _ = _week_stat(s, "active_users", start, "app")
        lines.append("　合計：%s%s" % (_cmp(cur_a, prev_a), note))
        lines.append("　内訳：Web版 %d人 ／ アプリ版 %d人（両方使った人は、両方に数えます）" % (web or 0, app_ or 0))
    lines.append("")

    # データベース
    size = _latest(s, "db_bytes")
    limit_mb = cfg.get("db_limit_mb")
    lines.append("■ データベースの使用容量")
    sl, show, bad = _state_lines(s, "db", ["db_bytes"], now)
    lines += sl
    if bad:
        problems.append("データベースの容量")
    if size is None or not show:
        lines.append("　未取得（まだ測定できていません）")
    else:
        week_ago = s.query(OpsMetric.value).filter(
            OpsMetric.key == "db_bytes", OpsMetric.measured_at <= usage.day_bounds(start)[0]
        ).order_by(OpsMetric.measured_at.desc()).first()
        growth = "" if not week_ago or week_ago[0] is None else "（対象週の初めから今まで %+.1fMB）" % ((size - week_ago[0]) / 1024 / 1024)
        if limit_mb:
            lines.append("　%s ／ 上限 %sMB（%.1f%%）%s" % (monitor.mb(size), "{:,}".format(limit_mb),
                                                    size / (limit_mb * 1024 * 1024) * 100, growth))
        else:
            lines.append("　%s（上限が未設定のため、使用率は判定できません）%s" % (monitor.mb(size), growth))
    lines.append("")

    # Cloudinary
    lines.append("■ Cloudinary の利用状況")
    sl, show, bad = _state_lines(s, "cloudinary", ["cld_credits_used", "cld_credits_pct", "cld_storage_bytes"], now)
    lines += sl
    if bad:
        problems.append("Cloudinary")
    st = s.get(OpsCheckState, "cloudinary")
    if not show:
        lines.append("　未取得（%s）" % ("まだ点検していません" if st is None or st.status == "never"
                                        else (st.summary or "点検に失敗")))
    else:
        used, lim, pct = _latest(s, "cld_credits_used"), _latest(s, "cld_credits_limit"), _latest(s, "cld_credits_pct")
        lines.append("　クレジット：%s ／ %s（%s）" % (
            "取得できません" if used is None else "%.2f" % used,
            "取得できません" if not lim else "%.2f" % lim,
            "使用率 取得できません" if pct is None else "使用率 %.1f%%" % pct))
        storage = _latest(s, "cld_storage_bytes")
        lines.append("　保存容量：%s" % ("取得できません" if storage is None else monitor.mb(storage)))
    lines.append("")

    # サーバー
    lo_utc, hi_utc = usage.day_bounds(start)[0], usage.day_bounds(end)[1]
    mem, cpu, resp = (_metric_max(s, k, lo_utc, hi_utc) for k in ("mem_pct", "cpu_pct", "resp_p95_ms"))
    sv = s.get(OpsCheckState, "server")
    lines.append("■ サーバーの負荷（アプリが自分で測った簡易測定値）")
    sl, show, bad = _state_lines(s, "server", ["mem_pct", "mem_used_bytes", "cpu_pct", "req_count"], now)
    lines += sl
    if bad:
        problems.append("サーバーの負荷")
    if show and sv is not None and sv.summary:
        lines.append("　最終測定の数値：%s" % sv.summary)
    week_measured = s.query(OpsMetric.id).filter(OpsMetric.key.in_(("mem_pct", "mem_used_bytes", "cpu_pct")),
                                                 OpsMetric.measured_at >= lo_utc, OpsMetric.measured_at < hi_utc).first()
    lines.append("　対象週の最大値：%s" % ("未取得（対象週に測定できていません）" if week_measured is None else
                 "メモリ %s　CPU %s　応答時間（遅いほうから5%%） %s" % (
                     "未取得" if mem is None else "%.0f%%" % mem,
                     "未取得" if cpu is None else "%.0f%%" % cpu,
                     "未取得" if resp is None else "%.0fミリ秒" % resp)))
    lines.append("")

    # 未解消の警告
    opens = s.query(OpsAlert).filter(OpsAlert.status == "open").order_by(OpsAlert.severity.asc(), OpsAlert.last_at.desc()).all()
    lines.append("■ 未解消の警告・緊急")
    if not opens:
        lines.append("　ありません")
    else:
        from ops import catalog
        for a in opens[:20]:
            lines.append("　・【%s】%s%s（最後の発生：%s）" % (
                "緊急" if a.severity == "critical" else "警告", catalog.info(a.kind)["title"],
                "／" + a.area if a.area else "", core.jst(a.last_at)))
        if len(opens) > 20:
            lines.append("　ほか %d件" % (len(opens) - 20))
    if problems:
        lines += ["", "■ ご注意：最新の情報が取れていない項目があります",
                  "　%s は、最新の情報ではない、または取得できていません。正常かどうかは確認できていません。" % "・".join(problems),
                  "　運営管理の画面で点検の状態を確かめ、外部監視が /healthz を開いているかを確認してください。"]
    lines += ["",
              "――――――――――",
              "・人数は日本時間の日付で数えています。集計を始める前の分は「記録なし」とし、推測では補っていません。",
              "・詳しくは、管理者ホーム →「運営管理」をご覧ください。",
              "・この報告を止める・曜日や時刻を変えるときは、運営管理の画面の「週1回の運営状況報告」から変えられます。"]
    critical = sum(1 for a in opens if a.severity == "critical")
    mark = "（未解消の緊急 %d件）" % critical if critical else ("（未解消の警告 %d件）" % len(opens) if opens else "")
    if problems:
        mark += "（最新の情報が取れていない項目あり）"
    subject = "【ミラー・週次報告・%s】%d/%d〜%d/%d の運営状況%s" % (env, start.month, start.day, end.month, end.day, mark)
    return subject, "\n".join(lines)


# ------------------------------------------------------------
# 送信（定期点検から10分ごと）
# ------------------------------------------------------------
def run(s, now=None):
    """(状態, 説明)。送る時刻を過ぎていて、その週がまだなら送る。"""
    now = now or datetime.utcnow()
    cfg = core.settings_dict(s)
    if not cfg.get("weekly_report_enabled"):
        return "ok", "週次報告は「送らない」設定です"
    sched, start, end = due_period(cfg, now)
    key = period_key(start, end)
    logs = s.query(OpsMailLog).filter(OpsMailLog.mail_kind == "weekly", OpsMailLog.detail.like(key + "%")).all()
    if any(l.status == "sent" for l in logs):
        return "ok", "%s の報告は送信済みです" % key
    # 曜日を変えた直後などに、短い間隔で二重に届かないように
    recent = s.query(OpsMailLog).filter(OpsMailLog.mail_kind == "weekly", OpsMailLog.status == "sent",
                                        OpsMailLog.sent_at > now - timedelta(days=6)).first()
    if recent is not None:
        return "ok", "前回の報告から6日たっていないため、送りません"
    if not core.mail_allowed():
        if not any(l.status == "skipped" for l in logs):
            s.add(OpsMailLog(sent_at=now, mail_kind="weekly", status="skipped",
                             detail=(key + "：この環境では送らない設定です（%s）" % core.env_label())[:300]))
            s.commit()
        return "ok", "この環境では送らない設定です"
    failed = [l for l in logs if l.status == "failed"]
    if len(failed) >= MAX_TRIES:
        return "error", "%s の報告は%d回失敗したため、送るのをやめました" % (key, MAX_TRIES)
    if failed and max(l.sent_at for l in failed) > now - RETRY_AFTER:
        return "ok", "送信に失敗したため、1時間後に送り直します"
    to = core.recipient(s)
    try:
        usage.collect(s)   # 送る前に集計を最新にする（週の最後の1時間の分も入れる）
    except Exception:  # noqa: BLE001 ── 失敗しても、保存済みの集計値で送る
        s.rollback()
    subject, body = build_report(s, start, end, now)
    if not to:
        err = "通知先メールアドレスが設定されていません"
    elif not feedback_notify.mail_configured():
        err = "メール送信の設定（MAIL_USERNAME / MAIL_PASSWORD）がありません"
    else:
        err = feedback_notify.send_mail(to, subject, body)
    s.add(OpsMailLog(sent_at=now, mail_kind="weekly", status="failed" if err else "sent",
                     detail=(key + ("：" + sanitize.clean(err) if err else ""))[:300]))
    s.commit()
    if err:
        return "error", "週次報告を送れませんでした（%s）" % sanitize.clean(err)
    return "ok", "%s の報告を送りました" % key


def preview(now=None):
    """管理画面の「見本を見る」用。いちばん最近の対象週で本文を作る（送らない）。"""
    with Session(db.engine) as s:
        cfg = core.settings_dict(s)
        _, start, end = due_period(cfg, now)
        return build_report(s, start, end, now)
