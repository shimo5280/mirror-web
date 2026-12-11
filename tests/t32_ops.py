import sys, os, time
from datetime import datetime, timedelta, date
D = sys.argv[1]; sys.path.insert(0, D); os.chdir(D)
os.environ["OPS_ALERT_MAIL"] = "1"; os.environ["OPS_ENV_NAME"] = "検証"
os.environ["MAIL_USERNAME"] = "sender@example.com"; os.environ["MAIL_PASSWORD"] = "dummy"
for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"): os.environ.pop(k, None)
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False; app.config["PROPAGATE_EXCEPTIONS"] = False
import feedback_notify
from extensions import db
from sqlalchemy.orm import Session
from sqlalchemy import inspect
from ops import core, monitor, usage, weekly
from ops.models import (OpsAlert, OpsEvent, OpsMailLog, OpsSettings, OpsMetric, OpsCheckState,
                        MemberUsageDay, OpsStat)
from models import AdminUser, User
from account_models import AccountWithdrawal
import account
SENT = []
MAILFAIL = {"err": None}
def fake_send(to, sub, body):
    if MAILFAIL["err"]:
        return MAILFAIL["err"]
    SENT.append((to, sub, body)); return None
feedback_notify.send_mail = fake_send
feedback_notify._run_in_background = lambda f, *a: f(*a)
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
def ctx(): return app.app_context()
def state(name):
    with ctx(): return db.session.get(OpsCheckState, name)
def rows():
    with ctx(): return MemberUsageDay.query.order_by(MemberUsageDay.user_id, MemberUsageDay.client).all()
def stat(period, start, key, dim=""):
    with ctx():
        r = db.session.get(OpsStat, (period, start, key, dim)); return None if r is None else r.value
def collect(now=None):
    with ctx():
        with Session(db.engine) as s: return usage.collect(s, now)
def setv(**kw):
    with ctx():
        s = db.session.get(OpsSettings, 1)
        for k, v in kw.items(): setattr(s, k, v)
        db.session.commit()

with ctx():
    a = AdminUser(username="boss"); a.set_password("adminpass123"); db.session.add(a)
    db.session.add(OpsSettings(id=1, alert_email="ops@example.com", error_threshold=5, error_window_minutes=10,
        daily_mail_limit=20, critical_daily_mail_limit=50, resend_hours_warning=6, resend_hours_critical=1, resolve_minutes=30))
    db.session.commit()
    cfg = core.settings_dict()
    cols = {c["name"] for c in inspect(db.engine).get_columns("member_usage_days")}
    admin_id = AdminUser.query.first().id
ok(cfg["weekly_report_enabled"] is False and cfg["weekly_report_weekday"] == 0 and cfg["weekly_report_hour"] == 9,
   "週次報告の初期値：送らない・月曜・9時")
ok(cols == {"day", "user_id", "client", "service", "first_at", "last_at"},
   "利用記録の表は 会員ID・日付・利用元・サービス・時刻 だけ（写真・操作内容・本文は持たない）")

print("【変更31の確認・修正：判定不能】")
with ctx(): monitor.run_due_checks(force=True)
st = state("db")
ok(st.status == "undetermined" and "判定ができません" in st.summary, "DBの上限が未設定 → 「正常」ではなく「判定不能」")
st = state("cloudinary")
ok(st.status == "unavailable", "Cloudinary の設定が無い → 点検できない（判定不能）")
orig_mem = monitor.container_memory
monitor.container_memory = lambda: (100 * 1024**2, None, "test")
with ctx():
    s_ = db.session.get(OpsCheckState, "server"); s_.last_started_at = None; db.session.commit()
    monitor.run_due_checks(force=True)
st = state("server")
ok(st.status == "undetermined" and "判定できない項目" in st.summary and "メモリの使用率" in st.summary,
   "メモリの上限やCPUが取れない → サーバーも「判定不能」（理由つき）")
monitor.container_memory = orig_mem
c = app.test_client()
with c.session_transaction() as sess: sess["admin_user_id"] = admin_id
t = c.get("/admin/ops").get_data(as_text=True)
ok("判定不能" in t and "点検：</b>成功（ただし判定に必要な情報が足りません）" in t and "実行できません（設定が無いため）" in t,
   "画面で「点検（取れたか）」と「判定（正常か）」を分けて表示")
with ctx():
    s_ = db.session.get(OpsSettings, 1); s_.db_limit_mb = 1000; db.session.commit()
    s_ = db.session.get(OpsCheckState, "db"); s_.last_started_at = None; db.session.commit()
    monitor.run_due_checks(force=True)
ok(state("db").status == "ok", "上限を入れると、判定できて「正常」")

print("【変更31の確認・修正：保存期間】")
with ctx():
    OpsMetric.query.delete(); db.session.commit()
    now = datetime.utcnow()
    jd = (now + timedelta(hours=9) - timedelta(days=9)).date()          # 9日前（日本時間の日）
    base = datetime(jd.year, jd.month, jd.day) - timedelta(hours=9)       # その日の0時（日本時間）
    for i, (m, r) in enumerate([(40, 10), (70, 20), (55, 5)]):
        at = base + timedelta(hours=2 + i * 8)
        db.session.add(OpsMetric(measured_at=at, source="server", key="mem_pct", value=m))
        db.session.add(OpsMetric(measured_at=at, source="server", key="req_count", value=r))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=3), source="server", key="mem_pct", value=33))
    d35 = (now - timedelta(days=35)).replace(hour=3, minute=0, second=0, microsecond=0)   # 同じ日の2件（日をまたがない時刻）
    db.session.add(OpsMetric(measured_at=d35, source="db", key="db_bytes", value=1))
    db.session.add(OpsMetric(measured_at=d35 + timedelta(hours=1), source="db", key="db_bytes", value=2))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=401), source="server_day", key="mem_pct", value=1))
    db.session.commit()
    with Session(db.engine) as s: monitor.thin_metrics(s)
    memd = OpsMetric.query.filter_by(key="mem_pct", source="server_day").all()
    reqd = OpsMetric.query.filter_by(key="req_count", source="server_day").all()
    memdetail = OpsMetric.query.filter_by(key="mem_pct", source="server").count()
    dbold = OpsMetric.query.filter(OpsMetric.key == "db_bytes", OpsMetric.measured_at < now - timedelta(days=30)).count()
    with Session(db.engine) as s: monitor.thin_metrics(s)
    memd2 = OpsMetric.query.filter_by(key="mem_pct", source="server_day").count()
ok(len(memd) == 1 and memd[0].value == 70 and len(reqd) == 1 and reqd[0].value == 35,
   "7日より古いサーバー負荷は1日1件に（メモリ＝その日の最大70%、アクセス数＝合計35件）")
ok(memdetail == 1, "7日以内のサーバー負荷は詳しいまま")
ok(dbold == 1, "30日より古い容量の記録は1日1件")
ok(memd2 == 1, "まとめた記録を、もう一度まとめ直さない／400日より古いものは削除")

print("【利用の記録】")
usage._forget_cache()
w = app.test_client()
r = w.post("/auth/login", data={"email": "a@example.com", "password": "apass1234"})
w.get("/"); w.get("/"); w.get("/static/css/style.css"); w.get("/healthz")
rs = rows()
ok(len(rs) == 1 and rs[0].client == "web" and rs[0].service == "mirror" and rs[0].user_id == 1, "Web版でログイン中の会員が使うと、その日1行だけ記録（web）")
first_last = rs[0].last_at
w.get("/")
ok(rows()[0].last_at == first_last, "2分以内は、何度使っても書き込まない（データベースへの書き込みを増やさない）")
api = app.test_client()
tok = api.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bpass1234"}).get_json()["token"]
api.get("/api/v1/me", headers={"Authorization": "Bearer " + tok})
api.get("/api/v1/me", headers={"Authorization": "Bearer " + tok})
rs = rows()
ok(len(rs) == 2 and rs[1].client == "app" and rs[1].user_id == 2, "アプリ版（合言葉でAPIを使った会員）は app として記録")
anon = app.test_client(); anon.get("/"); anon.get("/auth/login")
c.get("/admin/ops")
ok(len(rows()) == 2, "ログインしていない人・管理者の画面・静的ファイル・/healthz は数えない")
with ctx():
    usage._forget_cache()
    usage.touch(1, "web", now=datetime.utcnow() + timedelta(minutes=3))
ok(len(rows()) == 2 and rows()[0].last_at > first_last, "2分たつと「最後の利用時刻」だけ更新（行は増えない）")
with ctx():
    usage._forget_cache()
    usage.touch(1, "app")   # 同じ人がアプリでも使った
    usage._forget_cache()
    with Session(db.engine) as s:
        a1 = usage.active_counts(s, usage.today_jst(), usage.today_jst())
        rec = usage.recent_active(s)
ok(a1[""] == 2 and a1["web"] == 1 and a1["app"] == 2, "日別の利用者は同じ人を重複して数えない（全体2人、Web1・アプリ2）")
ok(rec == 2, "直近5分間に利用した会員数（目安）")

print("【会員数の集計】")
today = usage.today_jst()
collect()
ok(stat("day", today, "members_total") == 3 and stat("day", today, "registered_total") == 3 and stat("day", today, "withdrawing") == 0,
   "現在の会員数3・累計3・手続き中0")
ok(stat("day", today, "active_users") == 2 and stat("day", today, "active_users", "app") == 2, "日別の利用者数を集計値として保存")
ok(stat("day", today - timedelta(days=1), "signups") is None, "集計を始める前の日は作らない（推測で補わない）")
with ctx():
    db.session.add(AccountWithdrawal(user_id=3, withdrawn_at=datetime.utcnow())); db.session.commit()
collect()
ok(stat("day", today, "members_total") == 2 and stat("day", today, "withdrawing") == 1 and stat("day", today, "withdraw_started") == 1,
   "退会手続き：会員数から外し、手続き中1・退会手続き1")
with ctx():
    usage._forget_cache(); usage.touch(3, "web")
with ctx():
    with Session(db.engine) as s: usage.collect(s)
with ctx():
    w3 = db.session.get(AccountWithdrawal, AccountWithdrawal.query.filter_by(user_id=3).first().id)
    w3.withdrawn_at = datetime.utcnow() - timedelta(days=31); db.session.commit()
    account.purge_user(3)
before_active = stat("day", today, "active_users")
collect()
with ctx(): gone = MemberUsageDay.query.filter_by(user_id=3).count()
ok(gone == 0, "完全退会した会員の個人の利用記録は削除")
ok(stat("day", today, "active_users") == before_active == 3, "個人の記録が消えても、集計した利用者数は減らない（%s）" % before_active)
ok(stat("day", today, "purged_total") == 1 and stat("day", today, "registered_total") == 3 and stat("day", today, "members_total") == 2,
   "完全退会1・累計登録3のまま・会員2（集計値は残る）")
ok(stat("month", today.replace(day=1), "purged") == 1 and stat("month", today.replace(day=1), "signups") is not None,
   "月別の集計（完全退会1）")
with ctx():
    with Session(db.engine) as s:
        u = usage.current_counts(s)
ok(u["registered_total"] == 3, "累計登録者数＝会員＋手続き中＋完全退会")

print("【日をまたぐ・月別の重複なし・13か月】")
yday = today - timedelta(days=1)
with ctx():
    db.session.add(MemberUsageDay(day=yday, user_id=1, client="web", service="mirror", first_at=datetime.utcnow(), last_at=datetime.utcnow()))
    db.session.add(OpsStat(period="day", start=yday, key="members_total", dim="", value=3))
    OpsStat.query.filter_by(period="day", start=today, key="members_total").delete()  # 最後の集計が前日だった、という状態
    db.session.add(MemberUsageDay(day=today - timedelta(days=400), user_id=1, client="web", service="mirror",
                                  first_at=datetime.utcnow(), last_at=datetime.utcnow()))
    db.session.commit()
collect()
with ctx(): old = MemberUsageDay.query.filter(MemberUsageDay.day < today - timedelta(days=396)).count()
ok(old == 0, "13か月（396日）より古い個人の利用記録は削除")
ok(stat("day", yday, "active_users") == 1, "前日の分も数え直す（点検が日をまたいだ分）")
if yday.month == today.month:
    ok(stat("month", today.replace(day=1), "active_users") == 3, "月別の利用者数は、同じ人を何日使っても1人（3人）")
else:
    ok(True, "（月初のため月別の重複確認は省略）")

print("【点検の仕組みに乗る】")
with ctx():
    OpsCheckState.query.filter_by(name="members").delete(); db.session.commit()
    monitor.run_due_checks(); monitor.run_due_checks()
st = state("members")
ok(st is not None and st.status == "ok" and "会員" in st.summary, "1時間ごとの点検で集計（%s）" % st.summary)
with ctx():
    t1 = db.session.get(OpsCheckState, "members").last_started_at
    monitor.run_due_checks()
    t2 = db.session.get(OpsCheckState, "members").last_started_at
ok(t1 == t2, "1時間たつまで、何度 /healthz が開かれても集計しない")

print("【管理画面】")
t = c.get("/admin/ops").get_data(as_text=True)
for word in ("会員・利用状況", "現在の会員数", "累計登録者数", "退会手続き中", "完全退会者数", "本日の新規登録", "本日の利用者数",
             "直近5分間に利用した会員", "目安です（正確な同時接続数ではありません）", "会員数の推移", "日別の利用者数",
             "日別の新規登録・退会", "月別の利用者数", "月別の表", "記録なし", "<svg", "Web版", "アプリ版",
             "容量・負荷", "現在発生している異常", "警告メールの送信状況"):
    ok(word in t, "画面に「%s」" % word)

print("【週次報告】")
with ctx():
    cfg = dict(core.settings_dict(), weekly_report_weekday=0, weekly_report_hour=9)
sched, st_, en_ = weekly.due_period(cfg, datetime(2026, 12, 7, 0, 30))   # 12/7(月) 9:30 日本時間
ok(st_ == date(2026, 11, 30) and en_ == date(2026, 12, 6), "月曜9時 → 前週の月曜〜日曜（11/30〜12/6）")
sched, st_, en_ = weekly.due_period(cfg, datetime(2026, 12, 6, 23, 0))   # 12/7(月) 8:00 日本時間（まだ前）
ok(st_ == date(2026, 11, 23), "9時より前なら、前の週の分")

# 週次報告の点検は、決まった時刻（直近の水曜12時・日本時間＝送る時刻の月曜9時より後）で動かす。
# 実際の時刻で動かすと、月曜の朝9時前後に点検したときだけ「対象の週」が途中で変わり、結果が変わってしまうため。
_T = datetime.utcnow()
T0 = (_T - timedelta(days=(_T.weekday() - 2) % 7)).replace(hour=3, minute=0, second=0, microsecond=0)
if T0 > _T:
    T0 -= timedelta(days=7)
def wrun(now=None):
    now = now or T0
    with ctx():
        with Session(db.engine) as s: return weekly.run(s, now)
SENT.clear()
ok(wrun()[1].startswith("週次報告は「送らない」") and not SENT, "初期値（送らない）では送らない")
with ctx(): cur_cfg = core.settings_dict()
r = c.post("/admin/ops/settings", data=dict({k: v for k, v in cur_cfg.items() if v is not None and k not in ("weekly_report_enabled",)},
           alert_email="ops@example.com", weekly_report_form="1", weekly_report_enabled="1", weekly_report_weekday="0", weekly_report_hour="9",
           db_limit_mb="1000"), follow_redirects=True)
with ctx(): s_ = db.session.get(OpsSettings, 1)
ok(s_.weekly_report_enabled and s_.weekly_report_weekday == 0 and s_.weekly_report_hour == 9, "管理画面から 有効・曜日・時刻 を保存")
r = wrun()
ok(len(SENT) == 1 and "週次報告" in SENT[0][1], "送る時刻を過ぎていれば送る：" + (SENT[0][1] if SENT else ""))
body = SENT[0][2] if SENT else ""
for word in ("現在の会員数", "新規登録", "退会手続き", "完全退会", "この1週間の利用者数", "前週", "データベースの使用容量",
             "Cloudinary の利用状況", "取得できません", "サーバーの負荷", "未解消の警告・緊急", "推測では補っていません"):
    ok(word in body, "報告に「%s」" % word)
wrun(); wrun()
ok(len(SENT) == 1, "同じ週は二度送らない")
with ctx():
    OpsMailLog.query.filter_by(mail_kind="weekly").delete(); db.session.commit()
os.environ["OPS_ALERT_MAIL"] = "0"; SENT.clear()
wrun(); wrun()
with ctx(): sk = OpsMailLog.query.filter_by(mail_kind="weekly", status="skipped").count()
ok(not SENT and sk == 1, "検証環境（送らない設定）では送らず、「送らなかった」を1回だけ記録")
os.environ["OPS_ALERT_MAIL"] = "1"
MAILFAIL["err"] = "SMTPAuthenticationError"
wrun(); wrun()
with ctx(): fl = OpsMailLog.query.filter_by(mail_kind="weekly", status="failed").count()
ok(fl == 1, "失敗したら、1時間あけて送り直す（すぐには送り直さない）")
wrun(T0 + timedelta(hours=1, minutes=1)); wrun(T0 + timedelta(hours=2, minutes=2))
r4 = wrun(T0 + timedelta(hours=3, minutes=3))
with ctx(): fl = OpsMailLog.query.filter_by(mail_kind="weekly", status="failed").count()
ok(fl == 3 and r4[0] == "error", "3回失敗したら、その週は送るのをやめる（点検の失敗として警告の対象）")
MAILFAIL["err"] = None
with ctx():
    OpsMailLog.query.filter_by(mail_kind="weekly").delete(); db.session.commit()
SENT.clear()
with ctx():
    s_ = db.session.get(OpsCheckState, "weekly_report"); s_.last_started_at = None; db.session.commit()
    monitor.run_due_checks(force=True)
ok(not SENT, "「今すぐ点検」では週次報告を送らない")
with ctx():
    s_ = db.session.get(OpsCheckState, "weekly_report"); s_.last_started_at = None; db.session.commit()
    monitor.run_due_checks(); monitor.run_due_checks()
ok(len(SENT) == 1, "定期点検から送る（2回続けて点検しても1通）")
p = c.get("/admin/ops/weekly-preview")
ok(p.status_code == 200 and "見本" in p.get_data(as_text=True) and "現在の会員数" in p.get_data(as_text=True), "管理画面から報告メールの見本を見られる（送らない）")
ok(len(SENT) == 1, "見本を見ても送らない")
anon2 = app.test_client()
ok(anon2.get("/admin/ops/weekly-preview").status_code in (302, 401, 403), "見本は管理者だけ")
t = c.get("/admin/ops").get_data(as_text=True)
ok("週1回の運営状況報告" in t and "送る</span>（毎週月曜 9時ごろ" in t and "週次報告" in t, "画面に週次報告の設定・状態・送信履歴")
import tempfile; open(os.path.join(tempfile.gettempdir(), "mirror_weekly_sample.txt"), "w", encoding="utf-8").write("件名：%s\n\n%s" % (SENT[0][1], SENT[0][2]))
print("結果: %d / %d 合格" % (sum(res), len(res)))
