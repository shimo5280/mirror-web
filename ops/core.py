"""
ops/core.py ── 異常の記録・警告のまとめ・警告メール・復旧の確認
------------------------------------------------------------
record(kind, area, error_type, message)
    異常を1件記録する。同じ異常（種類＋場所）は1件の「警告」にまとめ、基準を超えたら管理者にメールする。
    ・緊急（critical）や immediate の種類は1件でも警告にする
    ・通常は「○分間に○件」（初期値：10分間に5件。管理画面で変更可）を超えたら警告にする
    ・この関数は何が起きても例外を外に出さない（運営管理の失敗で、利用者の画面を止めない）

sweep()
    定期の見回り（/healthz・管理画面・record のついでに、1分に1回まで）
    ・新しい発生が止まった警告を「解消」にして、メールしていたものには復旧通知を送る
    ・続いている警告は、決めた間隔（緊急1時間・警告6時間）で再通知する
    ・古い記録を消す（エラー記録30日・メール記録90日・解消済みの警告365日）

メールについて
    ・送信は既存の feedback_notify.send_mail（Gmail）を使う。結果は ops_mail_log に残す
    ・同じ警告は再通知の間隔までは送らない。通常の警告は1日の上限（初期値20通）まで
    ・緊急の警告は別枠（初期値50通）なので、通常の警告で埋もれない
    ・誤送信防止：テスト中（app.testing）は送らない。手元のパソコンでは、OPS_ALERT_MAIL=1 のときだけ送る
      （Render 上では、OPS_ALERT_MAIL=0 で止められる）
    ・データベースにつながらないときは、記録できないので、緊急のものだけを直接メールする（1時間に1通まで）
"""

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import current_app, has_app_context
from sqlalchemy import func
from sqlalchemy.orm import Session

import feedback_notify
from extensions import db
from ops import catalog, sanitize
from ops.models import OpsAlert, OpsEvent, OpsMailLog, OpsSettings

logger = logging.getLogger("ops")  # "mirror." の外に置く（記録の仕組みが自分自身を拾わないように）

JST = timezone(timedelta(hours=9))
EVENT_KEEP_DAYS = 30
MAIL_LOG_KEEP_DAYS = 90
ALERT_KEEP_DAYS = 365
DB_RESOLVE_MINUTES = 5          # データベースの異常は、5分発生が無ければ解消
SWEEP_EVERY_SECONDS = 60
EMERGENCY_EVERY_SECONDS = 3600  # データベースが使えないときの直接メールの間隔

DEFAULTS = {
    "alert_email": "",
    "error_threshold": 5,
    "error_window_minutes": 10,
    "daily_mail_limit": 20,
    "critical_daily_mail_limit": 50,
    "resend_hours_warning": 6,
    "resend_hours_critical": 1,
    "resolve_minutes": 30,
    # 運営管理②（容量・負荷）
    "usage_warn_pct": 80,
    "usage_crit_pct": 95,
    "mem_warn_pct": 85,
    "mem_crit_pct": 95,
    "cpu_warn_pct": 85,
    "cpu_crit_pct": 95,
    "resp_warn_ms": 2000,
    "resp_crit_ms": 5000,
    "spike_factor": 5,
    "spike_min_requests": 300,
    "db_limit_mb": None,               # 空なら使用率を出さない
    "cloudinary_credit_limit": None,   # 空なら Cloudinary の API の値を使う
    # 運営管理③（週1回の運営状況報告）
    "weekly_report_enabled": False,
    "weekly_report_weekday": 0,        # 月曜
    "weekly_report_hour": 9,           # 9時（日本時間）
}
OPTIONAL = {"db_limit_mb": (1, 10_000_000), "cloudinary_credit_limit": (0.1, 1_000_000)}  # 空でもよい設定
LIMITS = {  # 管理画面で変えられる範囲
    "error_threshold": (1, 1000),
    "error_window_minutes": (1, 1440),
    "daily_mail_limit": (1, 200),
    "critical_daily_mail_limit": (1, 300),
    "resend_hours_warning": (1, 168),
    "resend_hours_critical": (1, 24),
    "resolve_minutes": (5, 1440),
    "usage_warn_pct": (1, 100),
    "usage_crit_pct": (1, 100),
    "mem_warn_pct": (1, 100),
    "mem_crit_pct": (1, 100),
    "cpu_warn_pct": (1, 100),
    "cpu_crit_pct": (1, 100),
    "resp_warn_ms": (100, 120000),
    "resp_crit_ms": (100, 120000),
    "spike_factor": (2, 100),
    "spike_min_requests": (10, 1_000_000),
}

_state = {"last_sweep": 0.0, "last_recipient": None, "emergency": {}}
_lock = threading.Lock()


# ------------------------------------------------------------
# 環境・設定
# ------------------------------------------------------------
def env_label():
    """メールの件名などに付ける環境の名前（本番・検証の取り違え防止）。"""
    name = (os.environ.get("OPS_ENV_NAME") or "").strip()
    if name:
        return name[:20]
    if os.environ.get("RENDER"):
        svc = (os.environ.get("RENDER_SERVICE_NAME") or "").strip()
        return ("Render:" + svc[:30]) if svc else "Render"
    return "手元のパソコン"


def mail_allowed():
    """警告メールを本当に送ってよい環境か（テストや手元での誤送信を防ぐ）。"""
    try:
        if has_app_context() and current_app.testing:
            return False
    except Exception:
        pass
    flag = (os.environ.get("OPS_ALERT_MAIL") or "").strip()
    if flag == "0":
        return False
    if flag == "1":
        return True
    return bool(os.environ.get("RENDER"))


def settings_dict(session=None):
    s = session or db.session
    row = s.get(OpsSettings, 1)
    out = dict(DEFAULTS)
    if row is not None:
        for k in DEFAULTS:
            v = getattr(row, k)
            if v is not None:
                out[k] = v
    return out


def recipient(session=None):
    """警告の送り先。運営管理の通知先 → 空ならお問い合わせ通知の通知先 → 環境変数 OPS_ALERT_EMAIL。"""
    to = ""
    try:
        to = (settings_dict(session).get("alert_email") or "").strip()
        if not to:
            to = (feedback_notify.settings_view().get("email") or "").strip()
    except Exception:
        to = ""
    if not to:
        to = (os.environ.get("OPS_ALERT_EMAIL") or "").strip()
    if to:
        _state["last_recipient"] = to  # データベースが使えなくなったときのために覚えておく
    return to


def save_settings(form):
    """管理画面の設定を保存する。問題があれば日本語のエラー文を返す。"""
    email = (form.get("alert_email") or "").strip()
    if email:
        err = feedback_notify.validate_email(email)
        if err:
            return err
    values = {}
    for key, (lo, hi) in LIMITS.items():
        if key not in form and key in DEFAULTS and key not in ("error_threshold", "error_window_minutes",
                                                               "daily_mail_limit", "critical_daily_mail_limit",
                                                               "resend_hours_warning", "resend_hours_critical",
                                                               "resolve_minutes"):
            continue  # この画面に無い項目（保存済みの値を残す）
        try:
            v = int(str(form.get(key, "")).strip())
        except ValueError:
            return "数字で入力してください（%s）。" % key
        if not lo <= v <= hi:
            return "%s は %d〜%d の範囲で入力してください。" % (key, lo, hi)
        values[key] = v
    for key, (lo, hi) in OPTIONAL.items():
        if key not in form:
            continue
        raw = str(form.get(key, "")).strip()
        if raw == "":
            values[key] = None
            continue
        try:
            v = float(raw) if key == "cloudinary_credit_limit" else int(raw)
        except ValueError:
            return "数字で入力してください（%s）。" % key
        if not lo <= v <= hi:
            return "%s は %s〜%s の範囲で入力してください。" % (key, lo, hi)
        values[key] = v
    if "weekly_report_form" in form:
        values["weekly_report_enabled"] = form.get("weekly_report_enabled") in ("1", "on", "true")
        try:
            wd = int(form.get("weekly_report_weekday", 0))
            hour = int(form.get("weekly_report_hour", 9))
        except (TypeError, ValueError):
            return "週次報告の曜日・時刻を選んでください。"
        if not (0 <= wd <= 6 and 0 <= hour <= 23):
            return "週次報告の曜日・時刻を選んでください。"
        values["weekly_report_weekday"], values["weekly_report_hour"] = wd, hour
    for w, c in (("usage_warn_pct", "usage_crit_pct"), ("mem_warn_pct", "mem_crit_pct"),
                 ("cpu_warn_pct", "cpu_crit_pct"), ("resp_warn_ms", "resp_crit_ms")):
        if w in values and c in values and values[w] > values[c]:
            return "「警告」の基準は「緊急」の基準以下にしてください（%s・%s）。" % (w, c)
    row = db.session.get(OpsSettings, 1)
    if row is None:
        row = OpsSettings(id=1)
        db.session.add(row)
    row.alert_email = email or None
    for k, v in values.items():
        setattr(row, k, v)
    row.updated_at = datetime.utcnow()
    db.session.commit()
    return None


def jst(dt):
    if dt is None:
        return "—"
    return dt.replace(tzinfo=timezone.utc).astimezone(JST).strftime("%Y年%m月%d日 %H:%M")


# ------------------------------------------------------------
# 記録
# ------------------------------------------------------------
def _app():
    try:
        return current_app._get_current_object()
    except Exception:
        return None


def record(kind, area="", error_type=None, message=None, severity=None):
    """異常を1件記録する（例外は外に出さない）。severity を渡すと、種類の初期値より優先する（容量・負荷の警告／緊急）。"""
    app = _app()
    if app is None:
        return
    try:
        _record(app, kind, area, error_type, message, severity)
    except Exception as e:  # noqa: BLE001
        # データベースが使えない等で記録できなかった。緊急のものだけは直接メールする
        logger.error("運営管理：異常を記録できませんでした（%s）", type(e).__name__)
        if (severity or catalog.info(kind)["severity"]) == "critical":
            _emergency_mail(app, kind, area, error_type, message)


def _record(app, kind, area, error_type, message, severity=None):
    meta = catalog.info(kind)
    severity = severity or meta["severity"]
    area = (area or "")[:80]
    fp = (kind + "|" + area)[:130]
    msg = sanitize.clean(message)
    et = (error_type or None) and str(error_type)[:80]
    now = datetime.utcnow()
    to_send = []
    with Session(db.engine) as s:
        cfg = settings_dict(s)
        ev = OpsEvent(occurred_at=now, kind=kind, area=area, severity=severity, error_type=et, message=msg)
        s.add(ev)
        s.flush()
        alert = (
            s.query(OpsAlert).filter_by(fingerprint=fp, status="open")
            .order_by(OpsAlert.id.desc()).first()
        )
        if alert is not None:
            alert.count += 1
            alert.last_at = now
            alert.last_error_type = et or alert.last_error_type
            alert.last_message = msg or alert.last_message
            ev.alert_id = alert.id
            if severity == "critical" and alert.severity != "critical":
                # 警告 → 緊急に上がった：すぐ知らせる（再通知の間隔を待たない）
                alert.severity = "critical"
                to_send.append(_plan_mail(s, cfg, alert, "escalate", now))
            elif meta.get("resolve") == "check" and severity == "warning" and alert.severity == "critical":
                alert.severity = "warning"  # 緊急の基準は下回った（警告の基準はまだ超えている）。メールは送らない
        else:
            window_start = now - timedelta(minutes=cfg["error_window_minutes"])
            recent = (
                s.query(func.count(OpsEvent.id))
                .filter(OpsEvent.kind == kind, OpsEvent.area == area, OpsEvent.occurred_at >= window_start)
                .scalar()
            )
            if meta["immediate"] or recent >= cfg["error_threshold"]:
                alert = OpsAlert(
                    fingerprint=fp, kind=kind, area=area, severity=severity, status="open",
                    first_at=now, last_at=now, count=recent if not meta["immediate"] else 1,
                    last_error_type=et, last_message=msg, mail_count=0, count_at_last_mail=0,
                    recovery_mailed=False,
                )
                s.add(alert)
                s.flush()
                # この警告にまとめる（さかのぼって、同じ時間内の記録も結びつける）
                s.query(OpsEvent).filter(
                    OpsEvent.kind == kind, OpsEvent.area == area,
                    OpsEvent.occurred_at >= window_start, OpsEvent.alert_id.is_(None),
                ).update({"alert_id": alert.id}, synchronize_session=False)
                to_send.append(_plan_mail(s, cfg, alert, "alert", now))
        s.commit()
        to_send = [p for p in to_send if p]
    for plan in to_send:
        _dispatch(app, plan)
    sweep()


# ------------------------------------------------------------
# メール
# ------------------------------------------------------------
def _sent_in_last_day(s, critical, now):
    q = s.query(func.count(OpsMailLog.id)).filter(
        OpsMailLog.sent_at >= now - timedelta(hours=24),
        OpsMailLog.mail_kind.in_(["alert", "reminder", "escalate"]),
        OpsMailLog.status.in_(["sent", "failed"]),
    )
    q = q.filter(OpsMailLog.severity == "critical") if critical else q.filter(OpsMailLog.severity != "critical")
    return q.scalar() or 0


def _plan_mail(s, cfg, alert, mail_kind, now):
    """送るかどうかを決め、送るなら送る内容を返す（警告の「最後にメールした日時」もここで進める）。"""
    critical = alert.severity == "critical"
    limit = cfg["critical_daily_mail_limit"] if critical else cfg["daily_mail_limit"]
    if mail_kind in ("alert", "reminder", "escalate") and _sent_in_last_day(s, critical, now) >= limit:
        # 上限に達した：この警告は送らず、「上限に達しました」の知らせを1日1通だけ送る
        already = s.query(func.count(OpsMailLog.id)).filter(
            OpsMailLog.mail_kind == "cap", OpsMailLog.sent_at >= now - timedelta(hours=24),
            OpsMailLog.severity == ("critical" if critical else "warning"),
        ).scalar()
        s.add(OpsMailLog(sent_at=now, alert_id=alert.id, mail_kind=mail_kind, severity=alert.severity,
                         status="skipped", detail="1日の送信上限（%d通）に達したため送りませんでした" % limit))
        if already:
            return None
        s.add(OpsMailLog(sent_at=now, alert_id=None, mail_kind="cap", severity=("critical" if critical else "warning"),
                         status="queued", detail=None))
        return {"kind": "cap", "alert_id": alert.id, "severity": alert.severity, "limit": limit,
                "subject": None, "body": None}
    alert.last_mail_at = now
    alert.mail_count += 1
    alert.count_at_last_mail = alert.count
    if mail_kind == "recovery":
        alert.recovery_mailed = True
    subject, body = build_mail(alert, mail_kind)
    return {"kind": mail_kind, "alert_id": alert.id, "severity": alert.severity, "subject": subject, "body": body}


def _setting(key):
    try:
        return settings_dict()[key]
    except Exception:  # noqa: BLE001
        return DEFAULTS[key]


def _resend_hours(severity):
    try:
        cfg = settings_dict()
    except Exception:  # noqa: BLE001
        cfg = DEFAULTS
    return cfg["resend_hours_critical"] if severity == "critical" else cfg["resend_hours_warning"]


def build_mail(alert, mail_kind):
    """警告メールの件名と本文（日本語）。個人情報・秘密は入れない。"""
    meta = catalog.info(alert.kind)
    sev = catalog.SEVERITY_LABELS.get(alert.severity, alert.severity)
    env = env_label()
    how = meta.get("resolve", "quiet")
    if mail_kind == "recovery" and how == "quiet":
        # 新しい発生が止まっただけで、復旧を確かめたわけではない
        minutes = _setting("resolve_minutes")
        subject = "【ミラー・経過・%s】%s（%d分間、新たな異常は検知されていません）" % (env, meta["title"], minutes)
        lines = [
            "次の異常について、%d分間、新たな異常は検知されていません。" % minutes,
            "ただし、これは「新しい発生が無かった」というだけで、実際に復旧したかどうかは確認できていません。",
            "（例：その機能がたまたま使われていない間も、発生は止まって見えます）",
            "",
            "異常の内容：%s" % meta["title"],
            "機能・システム：%s%s" % (meta["system"], ("（場所：%s）" % alert.area) if alert.area else ""),
            "最初の発生：%s（日本時間）" % jst(alert.first_at),
            "最後の発生：%s（日本時間）" % jst(alert.last_at),
            "発生回数：%d回" % alert.count,
            "",
            "管理画面では「解消（新たな検知なし）」として扱います。また起きた場合は、あらためてお知らせします。",
            "心配な場合は、その機能を実際に使って、正しく動くか確かめてください。",
            "",
            "環境：%s　警告番号：#%d" % (env, alert.id),
        ]
        return subject, "\n".join(lines)
    if mail_kind == "recovery":
        confirm = ("データベースに再びつながることを確認しました。" if alert.kind == "db_unavailable"
                   else "点検で、数値が警告の基準を下回ったことを確認しました。")
        subject = "【ミラー・復旧・%s】%s（解消を確認しました）" % (env, meta["title"])
        lines = [
            "次の異常が、解消したことを確認しました。" + confirm,
            "",
            "異常の内容：%s" % meta["title"],
            "機能・システム：%s%s" % (meta["system"], ("（場所：%s）" % alert.area) if alert.area else ""),
            "最初の発生：%s（日本時間）" % jst(alert.first_at),
            "最後の発生：%s（日本時間）" % jst(alert.last_at),
            "発生回数：%d回" % alert.count,
            "",
            ("解消を確かめた点検の数値：%s" % alert.last_message.replace(" ｜ ", "、")) if how == "check" and alert.last_message else "",
            "また起きた場合は、あらためてお知らせします。",
            "",
            "環境：%s　警告番号：#%d" % (env, alert.id),
        ]
        return subject, "\n".join(lines)

    head = {"reminder": "続いています", "escalate": "「緊急」に上がりました"}.get(mail_kind, "発生しました")
    subject = "【ミラー・%s・%s】%s" % (sev, env, meta["title"])
    if mail_kind == "escalate":
        subject = "【ミラー・%s・%s】%s（警告から緊急に上がりました）" % (sev, env, meta["title"])
    lines = [
        "ミラーで、管理者の確認が必要な異常が%s。" % head,
        "",
        "■ 発生日時",
        "最初：%s（日本時間）" % jst(alert.first_at),
        "最新：%s（日本時間）" % jst(alert.last_at),
        "",
        "■ 異常が発生した機能・システム",
        meta["system"] + (("（場所：%s）" % alert.area) if alert.area else ""),
        "",
        "■ 異常の内容",
        meta["title"],
        meta["explain"],
        "",
    ]
    if how == "check" and alert.last_message:
        # 容量・負荷：現在の使用量と上限・使用率・増加状況（点検の数値。「｜」で区切って1行ずつ）
        lines += ["■ 現在の状況（点検の数値）"] + [p.strip() for p in alert.last_message.split("｜") if p.strip()]
        lines += ["未解消（基準を超えた点検の回数：%d回）" % alert.count, ""]
    else:
        lines += ["■ 現在の状況", "未解消（発生回数：%d回）" % alert.count, ""]
    lines += [
        "■ 緊急度",
        "%s：%s" % (sev, catalog.SEVERITY_HINT.get(alert.severity, "")),
        "",
    ]
    if meta.get("impact"):
        lines += ["■ 放置した場合に想定される影響", meta["impact"], ""]
    lines += [
        "■ 推奨される対応",
        meta["action"],
        "",
        "■ 調査用の情報（ChatGPT や Claude Code にそのまま渡せます）",
        "環境：%s" % env,
        "警告番号：#%d" % alert.id,
        "異常の種類（コード）：%s" % alert.kind,
        "場所：%s" % (alert.area or "—"),
        "エラーの型：%s" % (alert.last_error_type or "—"),
        "エラーの説明（個人情報・秘密は伏せ字）：%s" % (alert.last_message or "—"),
        "最初の発生（UTC）：%s" % alert.first_at.strftime("%Y-%m-%d %H:%M:%S"),
        "最新の発生（UTC）：%s" % alert.last_at.strftime("%Y-%m-%d %H:%M:%S"),
        "発生回数：%d" % alert.count,
        "プログラム：mirror-web（Flask）。運営管理の記録は ops/ にあります。",
        "",
        "同じ異常が続いている間は、%d時間ごとに再通知します（それまでは回数だけ数えます）。" % _resend_hours(alert.severity),
        "詳しくは、管理者ホームの「運営管理」を見てください。",
        "このメールには、会員のメールアドレス・パスワード・画像などの個人情報は入れていません。",
    ]
    return subject, "\n".join(lines)


def _cap_mail(plan):
    critical = plan["severity"] == "critical"
    subject = "【ミラー・%s・%s】警告メールが1日の上限に達しました" % ("緊急" if critical else "警告", env_label())
    body = "\n".join([
        "この24時間に送った%s警告メールが、上限（%d通）に達しました。" % ("緊急の" if critical else "", plan["limit"]),
        "これ以降の警告はメールせず、管理画面に記録します。",
        "",
        "推奨される対応：管理者ホームの「運営管理」で、未解消の警告を確認してください。",
        "（緊急の警告は、通常の警告とは別の上限で送るので、通常の警告で埋もれることはありません）",
        "",
        "環境：%s" % env_label(),
    ])
    return subject, body


def _dispatch(app, plan):
    """メールを裏で送り、結果を記録する。"""
    if plan["kind"] == "cap":
        plan["subject"], plan["body"] = _cap_mail(plan)

    def work():
        with app.app_context():
            _send_and_log(plan)

    if app.testing:
        work()  # テスト中は同じ流れで（ただし mail_allowed が False なので実際には送らない）
    else:
        feedback_notify._run_in_background(lambda: work())


def _send_and_log(plan):
    to = recipient()
    if not mail_allowed():
        status, detail = "skipped", "この環境では警告メールを送らない設定です（%s）" % env_label()
        logger.warning("運営管理：警告メール（送らない環境）：%s", plan["subject"])
    elif not to:
        status, detail = "failed", "通知先メールアドレスが設定されていません"
    elif not feedback_notify.mail_configured():
        status, detail = "failed", "メール送信の設定（MAIL_USERNAME / MAIL_PASSWORD）がありません"
    else:
        err = feedback_notify.send_mail(to, plan["subject"], plan["body"])
        status, detail = ("failed", err) if err else ("sent", None)
    try:
        with Session(db.engine) as s:
            if plan["kind"] == "cap":
                row = (s.query(OpsMailLog).filter_by(mail_kind="cap", status="queued")
                       .order_by(OpsMailLog.id.desc()).first())
                if row is not None:
                    row.status, row.detail = status, sanitize.clean(detail)
                    s.commit()
                    return
            s.add(OpsMailLog(sent_at=datetime.utcnow(), alert_id=plan.get("alert_id"), mail_kind=plan["kind"],
                             severity=plan.get("severity"), status=status, detail=sanitize.clean(detail)))
            s.commit()
    except Exception as e:  # noqa: BLE001
        logger.error("運営管理：メールの送信記録を残せませんでした（%s）", type(e).__name__)


def send_test_mail():
    """管理画面の「テスト送信」。(成功したか, 日本語の結果)"""
    to = recipient()
    if not to:
        return False, "通知先メールアドレスが設定されていません。"
    if not feedback_notify.mail_configured():
        return False, "メール送信の設定（環境変数 MAIL_USERNAME / MAIL_PASSWORD）がありません。"
    if not mail_allowed():
        # 検証環境（OPS_ALERT_MAIL=0）や手元のパソコンからの誤送信を防ぐ
        with Session(db.engine) as s:
            s.add(OpsMailLog(sent_at=datetime.utcnow(), mail_kind="test", status="skipped",
                             detail="この環境では警告メールを送らない設定です（%s）" % env_label()))
            s.commit()
        return False, ("この環境（%s）では警告メールを送らない設定のため、テスト送信もしませんでした。"
                       "送るには環境変数 OPS_ALERT_MAIL=1 を設定してください。" % env_label())
    subject = "【ミラー・テスト・%s】運営管理の警告メールのテスト" % env_label()
    body = ("これは、ミラーの運営管理（警告メール）のテストです。\n"
            "このメールが届いていれば、異常が起きたときの警告メールも、この宛先に届きます。\n\n環境：%s" % env_label())
    err = feedback_notify.send_mail(to, subject, body)
    with Session(db.engine) as s:
        s.add(OpsMailLog(sent_at=datetime.utcnow(), mail_kind="test", status="failed" if err else "sent",
                         detail=sanitize.clean(err)))
        s.commit()
    return (False, "送れませんでした：" + err) if err else (True, "テストメールを送りました（%s）。" % to)


def _emergency_mail(app, kind, area, error_type, message):
    """データベースに記録できないときの直接メール（緊急のみ・同じ種類は1時間に1通）。"""
    now = time.time()
    key = kind + "|" + (area or "")
    with _lock:
        if now - _state["emergency"].get(key, 0) < EMERGENCY_EVERY_SECONDS:
            return
        _state["emergency"][key] = now
    meta = catalog.info(kind)
    to = (os.environ.get("OPS_ALERT_EMAIL") or "").strip() or _state["last_recipient"]
    subject = "【ミラー・緊急・%s】%s" % (env_label(), meta["title"])
    body = "\n".join([
        "ミラーで緊急の異常が発生しました。データベースに記録できない状態のため、このメールだけを直接送っています。",
        "",
        "■ 発生日時：%s（日本時間）" % datetime.now(JST).strftime("%Y年%m月%d日 %H:%M"),
        "■ 機能・システム：%s%s" % (meta["system"], ("（場所：%s）" % area) if area else ""),
        "■ 異常の内容：%s" % meta["title"],
        meta["explain"],
        "■ 緊急度：緊急（すぐに確認が必要です）",
        "■ 推奨される対応：%s" % meta["action"],
        "",
        "■ 調査用の情報",
        "環境：%s　異常の種類：%s　エラーの型：%s" % (env_label(), kind, error_type or "—"),
        "エラーの説明：%s" % (sanitize.clean(message) or "—"),
        "",
        "同じ異常は1時間に1通までにしています。復旧したかどうかは、外部監視（/healthz）か Render の画面で確認してください。",
    ])
    if not to or not mail_allowed() or not feedback_notify.mail_configured():
        logger.error("運営管理：緊急の異常（%s）。メールは送れない状態です。", kind)
        return

    def work():
        err = feedback_notify.send_mail(to, subject, body)
        if err:
            logger.error("運営管理：緊急メールを送れませんでした：%s", err)

    if app.testing:
        work()
    else:
        threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------
# 見回り（解消の確認・再通知・古い記録の削除）
# ------------------------------------------------------------
def sweep(force=False):
    app = _app()
    if app is None:
        return
    with _lock:
        now_t = time.time()
        if not force and now_t - _state["last_sweep"] < SWEEP_EVERY_SECONDS:
            return
        _state["last_sweep"] = now_t
    try:
        _sweep(app)
    except Exception as e:  # noqa: BLE001
        logger.error("運営管理：見回りに失敗しました（%s）", type(e).__name__)


def _sweep(app):
    now = datetime.utcnow()
    plans = []
    with Session(db.engine) as s:
        cfg = settings_dict(s)
        for alert in s.query(OpsAlert).filter_by(status="open").all():
            how = catalog.info(alert.kind).get("resolve", "quiet")
            quiet = DB_RESOLVE_MINUTES if alert.kind == "db_unavailable" else cfg["resolve_minutes"]
            if how != "check" and alert.last_at <= now - timedelta(minutes=quiet):
                # 新しい発生が止まった → 解消（ほかの処理と同時でも、1回だけ解消にする）
                changed = s.query(OpsAlert).filter_by(id=alert.id, status="open").update(
                    {"status": "resolved", "resolved_at": now}, synchronize_session=False)
                if changed and alert.mail_count > 0 and alert.severity in ("critical", "warning"):
                    s.refresh(alert)
                    plans.append(_plan_mail(s, cfg, alert, "recovery", now))
                continue
            hours = cfg["resend_hours_critical"] if alert.severity == "critical" else cfg["resend_hours_warning"]
            if (alert.last_mail_at is not None and alert.last_mail_at <= now - timedelta(hours=hours)
                    and alert.count > alert.count_at_last_mail):
                plans.append(_plan_mail(s, cfg, alert, "reminder", now))
        # 古い記録を消す
        s.query(OpsEvent).filter(OpsEvent.occurred_at < now - timedelta(days=EVENT_KEEP_DAYS)).delete(synchronize_session=False)
        s.query(OpsMailLog).filter(OpsMailLog.sent_at < now - timedelta(days=MAIL_LOG_KEEP_DAYS)).delete(synchronize_session=False)
        s.query(OpsAlert).filter(OpsAlert.status == "resolved",
                                 OpsAlert.resolved_at < now - timedelta(days=ALERT_KEEP_DAYS)).delete(synchronize_session=False)
        s.commit()
    for plan in plans:
        if plan:
            _dispatch(app, plan)


def resolve_confirmed(kind, area="", message=None):
    """点検で「基準を下回った」ことを確かめたときの解消。メールしていたものには「解消を確認しました」を送る。
    message：解消を確かめた点検の数値（復旧通知に「最後の点検の数値」として書く）"""
    app = _app()
    if app is None:
        return
    fp = (kind + "|" + (area or "")[:80])[:130]
    now = datetime.utcnow()
    plans = []
    try:
        with Session(db.engine) as s:
            cfg = settings_dict(s)
            for alert in s.query(OpsAlert).filter_by(fingerprint=fp, status="open").all():
                values = {"status": "resolved", "resolved_at": now}
                if message:
                    values["last_message"] = sanitize.clean(message)
                changed = s.query(OpsAlert).filter_by(id=alert.id, status="open").update(
                    values, synchronize_session=False)
                if changed and alert.mail_count > 0:
                    s.refresh(alert)
                    plans.append(_plan_mail(s, cfg, alert, "recovery", now))
            s.commit()
    except Exception as e:  # noqa: BLE001
        logger.error("運営管理：解消の記録に失敗しました（%s）", type(e).__name__)
        return
    for plan in plans:
        if plan:
            _dispatch(app, plan)


def resolve_manually(alert_id):
    """管理画面の「解消済みにする」。復旧通知は送らない（管理者が自分で確認したため）。"""
    alert = db.session.get(OpsAlert, alert_id)
    if alert is None or alert.status != "open":
        return False
    alert.status = "resolved"
    alert.resolved_at = datetime.utcnow()
    alert.recovery_mailed = True
    db.session.commit()
    return True


# ------------------------------------------------------------
# 外部監視（/healthz）のための点検
# ------------------------------------------------------------
def notify_problem():
    """警告メールを届けられない状態なら、その理由（外部には出さない）。問題なければ None。"""
    if not mail_allowed():
        return None  # 手元・テストでは見ない
    if not feedback_notify.mail_configured():
        return "mail_not_configured"
    if not recipient():
        return "no_recipient"
    with Session(db.engine) as s:
        last = (s.query(OpsMailLog).filter(OpsMailLog.mail_kind.in_(["alert", "reminder", "escalate", "recovery", "test", "cap"]),
                                           OpsMailLog.status.in_(["sent", "failed"]))
                .order_by(OpsMailLog.sent_at.desc(), OpsMailLog.id.desc()).first())
        open_alerts = s.query(func.count(OpsAlert.id)).filter_by(status="open").scalar() or 0
    if last is not None and last.status == "failed" and open_alerts:
        return "alert_mail_failing"
    return None
