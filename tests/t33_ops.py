import sys, os, re
from datetime import datetime, timedelta
D = sys.argv[1]; sys.path.insert(0, D); os.chdir(D)
os.environ["OPS_ALERT_MAIL"] = "1"; os.environ["OPS_ENV_NAME"] = "検証"
for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"): os.environ.pop(k, None)
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False; app.config["PROPAGATE_EXCEPTIONS"] = False
from extensions import db
import feedback_notify
feedback_notify.send_mail = lambda *a, **k: None   # 本物のメールは送らない
from sqlalchemy import inspect
from sqlalchemy.orm import Session
from ops import core, monitor, usage, weekly
from ops.models import OpsSettings, OpsMetric, OpsCheckState, MemberUsageDay, OpsStat
from models import AdminUser, User
from account_models import AccountWithdrawal
import account
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
def ctx(): return app.app_context()
now = datetime.utcnow()
today = usage.today_jst(now); wk = usage.week_start(today); mo = usage.month_start(today)
other = today - timedelta(days=1) if today - timedelta(days=1) >= max(wk, mo) else None   # 同じ週・同じ月の別の日
def use(uid, client, day=today):
    with ctx():
        t = usage.day_bounds(day)[0] + timedelta(hours=10) if day != today else datetime.utcnow()
        r = db.session.get(MemberUsageDay, (day, uid, client, "mirror"))
        if r is None:
            db.session.add(MemberUsageDay(day=day, user_id=uid, client=client, service="mirror", first_at=t, last_at=t))
        db.session.commit()
def collect():
    with ctx():
        with Session(db.engine) as s: usage.collect(s)
def v(period, start, dim=""):
    with ctx():
        r = db.session.get(OpsStat, (period, start, "active_users", dim)); return None if r is None else int(r.value)
def trio(period, start): return (v(period, start), v(period, start, "web"), v(period, start, "app"))
def purge(uid):
    with ctx():
        db.session.add(AccountWithdrawal(user_id=uid, withdrawn_at=datetime.utcnow() - timedelta(days=31))); db.session.commit()
        account.purge_user(uid)
def new_member(email):
    with ctx():
        u = User(email=email, password_hash="x", auth_provider="email", onboarding_completed=True,
                 terms_agreed_version=__import__("auth").CURRENT_TERMS_VERSION, terms_agreed_at=datetime.utcnow(), created_at=datetime.utcnow())
        db.session.add(u); db.session.commit(); return u.id

with ctx():
    a = AdminUser(username="boss"); a.set_password("adminpass123"); db.session.add(a)
    db.session.add(OpsSettings(id=1, alert_email="ops@example.com", error_threshold=5, error_window_minutes=10,
        daily_mail_limit=20, critical_daily_mail_limit=50, resend_hours_warning=6, resend_hours_critical=1, resolve_minutes=30))
    db.session.commit(); admin_id = a.id

print("【1. 完全退会の後の利用者数】")
use(1, "web"); use(2, "app"); use(3, "web"); use(3, "app")
if other: use(3, "web", other)
collect()
ok(trio("day", today) == (3, 2, 2) and trio("week", wk) == (3, 2, 2) and trio("month", mo) == (3, 2, 2),
   "退会前：日・週・月とも 全体3・Web2・アプリ2")
purge(3)
collect()
with ctx(): left = MemberUsageDay.query.filter_by(user_id=3).count()
ok(left == 0, "完全退会した会員の個人の利用記録は、これまでどおり削除")
ok(trio("day", today) == (3, 2, 2) and trio("week", wk) == (3, 2, 2) and trio("month", mo) == (3, 2, 2),
   "記録を消した後も、日・週・月とも 全体3・Web2・アプリ2 のまま")
if other:
    ok(v("day", other) in (None, 1) and v("week", wk) == 3, "2日使った人も、週・月では1人（別の日の日別も1人のまま）")
with ctx():
    cols = {c["name"] for c in inspect(db.engine).get_columns("ops_stats")}
    rm = OpsStat.query.filter_by(key="active_removed").all()
ok("user_id" not in cols and all(r.value >= 1 for r in rm) and rm,
   "残るのは期間ごとの人数だけ（会員ID・メールなど個人の情報は残さない）")
n4 = new_member("new4@example.com"); use(n4, "web")
collect()
ok(trio("day", today) == (4, 3, 2) and trio("week", wk) == (4, 3, 2) and trio("month", mo) == (4, 3, 2),
   "その後に新しい人が使うと、日・週・月とも 全体4・Web3・アプリ2（減らない・増え方も正しい）")
collect(); collect()
ok(trio("day", today) == (4, 3, 2) and trio("month", mo) == (4, 3, 2), "何度数え直しても、重複して増えない")
use(1, "web"); use(1, "app")
collect()
ok(trio("day", today) == (4, 3, 3) and trio("week", wk) == (4, 3, 3), "同じ人がアプリでも使うと、全体は4のまま・アプリだけ3")
purge(n4); purge(1)
collect()
ok(trio("day", today) == (4, 3, 3) and trio("week", wk) == (4, 3, 3) and trio("month", mo) == (4, 3, 3),
   "続けて2人が完全退会しても、日・週・月の数と内訳はそのまま")
n5 = new_member("new5@example.com"); use(n5, "app"); use(2, "app")
collect()
ok(trio("day", today) == (5, 3, 4) and trio("week", wk) == (5, 3, 4) and trio("month", mo) == (5, 3, 4),
   "さらに新しい人（アプリ）が使うと 全体5・Web3・アプリ4（すでに使った人は重ねない）")
# 古い期間（確定済み）は、13か月の削除をしても書き換えない
old = today - timedelta(days=400)
with ctx():
    db.session.add(OpsStat(period="month", start=usage.month_start(old), key="active_users", dim="", value=77))
    db.session.add(MemberUsageDay(day=old, user_id=2, client="web", service="mirror", first_at=now, last_at=now))
    db.session.commit()
collect()
with ctx(): oldrows = MemberUsageDay.query.filter(MemberUsageDay.day == old).count()
ok(oldrows == 0 and v("month", usage.month_start(old)) == 77, "13か月より古い個人の記録は消し、その月の集計値は変えない")

print("【1. 管理画面と週次報告メールの一致】")
c = app.test_client()
with c.session_transaction() as sess: sess["admin_user_id"] = admin_id
t = c.get("/admin/ops").get_data(as_text=True)
label = "%d/%d〜%d/%d" % (wk.month, wk.day, (wk + timedelta(days=6)).month, (wk + timedelta(days=6)).day)
m = re.search(re.escape(label) + r"</td>\s*<td>(\d+)</td><td>(\d+)</td><td>(\d+)</td>\s*<td>(\d+)</td><td>(\d+)</td><td>(\d+)</td>", t)
ok(m is not None and m.groups()[3:] == ("5", "3", "4"), "管理画面の「週別の表」：今週 全体5・Web3・アプリ4")
with ctx():
    with Session(db.engine) as s:
        subject, body = weekly.build_report(s, wk, wk + timedelta(days=6))
ok("合計：5人" in body and "Web版 3人 ／ アプリ版 4人" in body, "週次報告メールの同じ週：全体5・Web3・アプリ4（画面と一致）")
sig = re.search(r"新規登録：(\d+)人", body)
ok(m is not None and sig is not None and sig.group(1) == m.group(1), "新規登録の数も画面と一致（%s人）" % (sig.group(1) if sig else "?"))
with ctx():
    cfg = dict(core.settings_dict(), weekly_report_weekday=3, weekly_report_hour=9)
_, s_, e_ = weekly.due_period(cfg, datetime(2026, 12, 10, 1, 0))   # 12/10(木) 10:00
ok(s_ == datetime(2026, 11, 30).date() and e_ == datetime(2026, 12, 6).date(),
   "送る曜日を変えても、対象は月曜〜日曜の週（画面の週別の表と同じ区切り）")

print("【2. 週次報告：最終測定日時と鮮度】")
def report():
    with ctx():
        with Session(db.engine) as s:
            return weekly.build_report(s, wk - timedelta(days=7), wk - timedelta(days=1))
sub, body = report()
sec = lambda name: body.split("■ " + name)[1].split("■")[0]
ok("状態：未取得" in sec("データベースの使用容量") and "最終測定：未取得" in sec("データベースの使用容量"),
   "まだ点検していない → データベース：状態・最終測定とも「未取得」")
ok("最終測定：未取得" in sec("Cloudinary の利用状況") and "最終測定：未取得" in sec("サーバーの負荷"), "Cloudinary・サーバーも「未取得」")
ok("最新の情報が取れていない項目あり" in sub and "正常かどうかは確認できていません" in body, "件名と本文で、確認できていないことを知らせる")
ok("正常" not in sec("データベースの使用容量") + sec("サーバーの負荷"), "未取得のものを「正常」と書かない")
# 点検して新しい情報がある
monitor.container_memory = lambda: (300 * 1024**2, 1024 * 1024**2, "test")
with ctx():
    s_ = db.session.get(OpsSettings, 1); s_.db_limit_mb = 1000; db.session.commit()
    monitor.run_due_checks(force=True)
    st = db.session.get(OpsCheckState, "server"); st.status = "ok"; db.session.commit()
sub, body = report()
db_sec, sv_sec = sec("データベースの使用容量"), sec("サーバーの負荷")
jst_now = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y")
ok("状態：正常" in db_sec and re.search(r"最終測定：\d{4}.*（日本時間）", db_sec) and "最新の情報ではありません" not in db_sec,
   "新しい情報：データベース「正常」＋最終測定日時（日本時間）")
ok("状態：正常" in sv_sec and re.search(r"最終測定：\d{4}.*（日本時間）", sv_sec) and "最新の情報ではありません" not in sv_sec,
   "新しい情報：サーバー「正常」＋最終測定日時（日本時間）")
cl = sec("Cloudinary の利用状況")
ok("判定不能（点検できません）" in cl and "最終測定：未取得" in cl, "Cloudinary の設定が無い → 「判定不能」「未取得」")
# 点検が止まって古くなった（データベース：1時間ごと×3＝3時間より前）
with ctx():
    old_t = datetime.utcnow() - timedelta(hours=5)
    st = db.session.get(OpsCheckState, "db"); st.last_ok_at = old_t; st.last_finished_at = old_t; st.status = "ok"
    for r in OpsMetric.query.filter_by(source="db").all(): r.measured_at = old_t
    st = db.session.get(OpsCheckState, "server"); st.last_ok_at = datetime.utcnow() - timedelta(minutes=20); st.status = "ok"
    db.session.commit()
sub, body = report()
db_sec, sv_sec = sec("データベースの使用容量"), sec("サーバーの負荷")
ok("最新の情報ではありません" in db_sec and "状態：正常" not in db_sec and "判定不能（情報が古いため）" in db_sec,
   "古い情報（5時間前）：「最新の情報ではありません」、正常とは書かない")
ok(core.jst(old_t) in db_sec, "古い情報には、その最終測定日時（日本時間：%s）を書く" % core.jst(old_t))
ok("最新の情報ではありません" in sv_sec and "状態：正常" not in sv_sec, "サーバー（5分ごと×3＝15分より前）も「最新の情報ではありません」")
ok("最新の情報が取れていない項目あり" in sub and "データベースの容量" in body.split("ご注意")[1] and "サーバーの負荷" in body.split("ご注意")[1], "件名と「ご注意」に、古い項目を書く")
t = c.get("/admin/ops").get_data(as_text=True)
ok("点検が古い" in t, "運営管理の画面も同じ基準で「点検が古い」（メールと一致）")
# 点検に失敗している（前の数値はある）
with ctx():
    st = db.session.get(OpsCheckState, "db"); st.status = "error"; st.summary = "点検に失敗しました（OperationalError）"
    st.last_finished_at = datetime.utcnow(); db.session.commit()
sub, body = report()
db_sec = sec("データベースの使用容量")
ok("判定不能（点検に失敗）" in db_sec and "最新の情報ではありません" in db_sec and "OperationalError" in db_sec,
   "点検に失敗：「判定不能（点検に失敗）」＋前の数値は「最新の情報ではありません」")
p = c.get("/admin/ops/weekly-preview").get_data(as_text=True)
ok("最終測定" in p and "最新の情報ではありません" in p, "管理画面の「見本を見る」も同じ内容")
import tempfile; open(os.path.join(tempfile.gettempdir(), "mirror_weekly33_stale.txt"), "w", encoding="utf-8").write("件名：%s\n\n%s" % (sub, body))
print("結果: %d / %d 合格" % (sum(res), len(res)))
