import sys, os, time
from datetime import datetime, timedelta
D = sys.argv[1]; sys.path.insert(0, D); os.chdir(D)
os.environ["OPS_ALERT_MAIL"] = "1"; os.environ["OPS_ENV_NAME"] = "検証"
os.environ["MAIL_USERNAME"] = "sender@example.com"; os.environ["MAIL_PASSWORD"] = "dummy"
for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"): os.environ.pop(k, None)
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False; app.config["PROPAGATE_EXCEPTIONS"] = False
import feedback_notify
from extensions import db
from ops import core, monitor
import ops.health as H
from ops.models import OpsAlert, OpsEvent, OpsMailLog, OpsSettings, OpsMetric, OpsCheckState
from models import AdminUser
SENT = []
feedback_notify.send_mail = lambda to, sub, body: SENT.append((to, sub, body)) or None
feedback_notify._run_in_background = lambda f, *a: f(*a)
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
def ctx(): return app.app_context()
def alerts(**kw):
    with ctx(): return OpsAlert.query.filter_by(**kw).all()
def setv(**kw):
    with ctx():
        s = db.session.get(OpsSettings, 1)
        for k, v in kw.items(): setattr(s, k, v)
        db.session.commit()
def reset():
    with ctx():
        for M in (OpsEvent, OpsAlert, OpsMailLog, OpsMetric, OpsCheckState): M.query.delete()
        db.session.commit()
    SENT.clear(); core._state["last_sweep"] = 0; monitor._cpu_prev.update({"usage": None, "at": None})
def run(force=True):
    with ctx(): monitor.run_due_checks(force=force)
def state(name):
    with ctx(): return db.session.get(OpsCheckState, name)

with ctx():
    a = AdminUser(username="boss"); a.set_password("adminpass123"); db.session.add(a)
    db.session.add(OpsSettings(id=1, alert_email="ops@example.com", error_threshold=5, error_window_minutes=10,
        daily_mail_limit=20, critical_daily_mail_limit=50, resend_hours_warning=6, resend_hours_critical=1, resolve_minutes=30))
    db.session.commit()
    st = core.settings_dict()
ok(st["usage_warn_pct"] == 80 and st["usage_crit_pct"] == 95 and st["db_limit_mb"] is None, "既存の設定の行に、容量の基準の初期値（80%・95%）が入る")
c = app.test_client()

print("【変更30の追加修正】")
reset(); setv(error_threshold=1)
with ctx(): core.record("server_error", "/x", "RuntimeError", "x")
with ctx():
    a = OpsAlert.query.first(); a.last_at = datetime.utcnow() - timedelta(minutes=31); db.session.commit()
    core.sweep(force=True)
rec = SENT[-1]
ok("30分間、新たな異常は検知されていません" in rec[1] and "解消しました" not in rec[1] and "解消を確認" not in rec[1], "エラーの警告は、30分発生が無いだけでは復旧と断定しない（件名）：" + rec[1])
ok("実際に復旧したかどうかは確認できていません" in rec[2], "本文にも「復旧は確認できていない」と書く")
reset()
with ctx(): core.record("db_unavailable", "/healthz", "OperationalError", "x")
with ctx():
    a = OpsAlert.query.first(); a.last_at = datetime.utcnow() - timedelta(minutes=6); db.session.commit()
    core.sweep(force=True)
ok("解消を確認しました" in SENT[-1][1] and "再びつながる" in SENT[-1][2], "データベースの異常は、つながることを確かめて「解消を確認」")
setv(error_threshold=5)
os.environ["OPS_ALERT_MAIL"] = "0"; n = len(SENT)
with c.session_transaction() as sess:
    with ctx(): sess["admin_user_id"] = AdminUser.query.first().id
r = c.post("/admin/ops/test", follow_redirects=True)
ok(len(SENT) == n and "テスト送信もしませんでした" in r.get_data(as_text=True), "OPS_ALERT_MAIL=0 の環境では、テスト送信もしない")
with ctx(): ok(OpsMailLog.query.order_by(OpsMailLog.id.desc()).first().status == "skipped", "送らなかったことを記録")
os.environ["OPS_ALERT_MAIL"] = "1"
ok("Gmail の障害は、警告メールを送ろうとして失敗したときに初めて分かります" in c.get("/admin/ops").get_data(as_text=True), "Gmail の検知の制約を、運営管理の画面に明記")

print("【データベースの容量】")
reset()
with ctx():
    from sqlalchemy.orm import Session
    with Session(db.engine) as s: real_size = monitor.db_size_bytes(s)
ok(real_size and real_size > 0, "このデータベースの実際の大きさを取得できた（%s）" % monitor.mb(real_size))
real_db_size = monitor.db_size_bytes
SIZE = {"v": 850 * 1024**2}
monitor.db_size_bytes = lambda s: SIZE["v"]
setv(db_limit_mb=1000)
run()
st = state("db"); al = alerts(kind="db_capacity", status="open")
ok(st.status == "warning" and len(al) == 1 and al[0].severity == "warning", "使用率が80%%を超えたら「警告」（%s）" % st.summary[:60])
body = SENT[-1][2]
for need in ["■ 異常が発生した機能・システム", "使用量と上限：", "使用率：", "増加状況：", "■ 緊急度", "■ 放置した場合に想定される影響", "■ 推奨される対応", "■ 調査用の情報"]:
    ok(need in body, "警告メールに「%s」" % need)
SIZE["v"] = 970 * 1024**2
with ctx():
    s_ = db.session.get(OpsCheckState, "db"); s_.last_started_at = None; db.session.commit()
run()
al = alerts(kind="db_capacity", status="open")
ok(al[0].severity == "critical" and "緊急に上がりました" in SENT[-1][1], "95%を超えたら「緊急」に上がり、すぐ知らせる")
SIZE["v"] = 500 * 1024**2
with ctx():
    s_ = db.session.get(OpsCheckState, "db"); s_.last_started_at = None; db.session.commit()
run()
monitor.db_size_bytes = real_db_size
ok(alerts(kind="db_capacity", status="open") == [] and "解消を確認しました" in SENT[-1][1] and "数値が警告の基準を下回った" in SENT[-1][2], "基準を下回ったら「解消を確認」")
ok("500.0MB" in SENT[-1][2] and "970.0MB" not in SENT[-1][2], "復旧通知には、解消を確かめた点検の数値（500MB）を書く")
with ctx():
    base = datetime.utcnow() - timedelta(days=3)
    pts = [(base + timedelta(days=i), 100e6 + i * 10e6) for i in range(4)]
    days = monitor.estimate_days_to_limit(pts, 200e6)
ok(days is not None and 6 < days < 8, "増え方から上限までの日数を推定（1日10MB増・残り70MB → 約7日：%.1f日）" % (days or -1))
ok(monitor.estimate_days_to_limit(pts[:1], 200e6) is None and monitor.estimate_days_to_limit(pts, None) is None, "推定できないときは推定しない")

print("【Cloudinary】")
reset(); run()
st = state("cloudinary")
ok(st.status == "unavailable" and "取得できません" in st.summary and alerts() == [], "設定が無ければ「取得不能」（推測の値は出さない・警告にはしない）")
for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"): os.environ[k] = "x"
calls = {"n": 0}
U = {"plan": "Free", "credits": {"usage": 21.5, "limit": 25, "used_percent": 86.0},
     "storage": {"usage": 3 * 1024**3}, "bandwidth": {"usage": 2 * 1024**3}}
def fake_usage():
    calls["n"] += 1; return U
monitor.fetch_cloudinary_usage = fake_usage
reset(); run()
st = state("cloudinary"); al = alerts(kind="cloudinary_usage", status="open")
ok(st.status == "warning" and len(al) == 1, "クレジットの使用率86% → 警告")
ok("21.50 クレジット" in SENT[-1][2] and "保存容量" in SENT[-1][2], "メールに使用クレジット・上限・保存容量")
run(); ok(calls["n"] == 1, "「今すぐ点検」でも、Cloudinary は10分に1回まで（APIを叩きすぎない）")
U = {"plan": "Free", "credits": {"usage": 5.0}, "storage": {"usage": 1}}
with ctx():
    s_ = db.session.get(OpsCheckState, "cloudinary"); s_.last_started_at = None; db.session.commit()
run(); st = state("cloudinary")
ok("上限・使用率が取得できないため" in st.summary and "取得できません" in st.summary and st.status == "undetermined", "上限が取れないときは「取得できません」と表示し、推測しない（判定は「判定不能」）")
def broken(): raise TimeoutError("x")
monitor.fetch_cloudinary_usage = broken
reset()
for i in range(3):
    with ctx():
        s_ = db.session.get(OpsCheckState, "cloudinary")
        if s_: s_.last_started_at = None; db.session.commit()
    run()
st = state("cloudinary")
ok(st.status == "error" and st.consecutive_failures == 3, "取得に失敗したら「取得不能（失敗）」で、正常とは表示しない")
ok(len(alerts(kind="check_failed", status="open")) == 1, "3回続けて失敗したら「点検ができていません」の警告")
monitor.fetch_cloudinary_usage = fake_usage; U = {"credits": {"usage": 1, "limit": 25}}
with ctx():
    s_ = db.session.get(OpsCheckState, "cloudinary"); s_.last_started_at = None; db.session.commit()
run(); ok(alerts(kind="check_failed", status="open") == [], "点検が成功したら、その警告は解消を確認")
for k in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"): os.environ.pop(k)

print("【サーバーの負荷】")
reset()
real_mem, real_cpu = monitor.container_memory, monitor.container_cpu_pct
monitor.container_memory = lambda: (900 * 1024**2, 1000 * 1024**2, "test")
run(); al = alerts(kind="memory_high", status="open")
ok(len(al) == 1 and al[0].severity == "warning", "メモリ使用率90% → 警告（初期値 85%）")
ok("コンテナ全体の簡易測定" in SENT[-1][2], "メールに「簡易測定」であることを明記")
monitor.container_memory = lambda: (300 * 1024**2, 1000 * 1024**2, "test")
with ctx():
    s_ = db.session.get(OpsCheckState, "server"); s_.last_started_at = None; db.session.commit()
run(); ok(alerts(kind="memory_high", status="open") == [], "メモリが下がったら解消を確認")
monitor.container_cpu_pct = lambda: 97.0
for i in range(3):
    with ctx():
        s_ = db.session.get(OpsCheckState, "server"); s_.last_started_at = None; db.session.commit()
    if i < 2:
        run(); ok(alerts(kind="cpu_high", status="open") == [], "CPU97%%：%d回目ではまだ警告にしない（一時的な上昇は無視）" % (i + 1))
    else:
        run()
al = alerts(kind="cpu_high", status="open"); ok(len(al) == 1 and al[0].severity == "critical", "CPU97%が3回続いたら緊急")
monitor.container_cpu_pct = real_cpu; monitor.container_memory = real_mem
reset()
with monitor._req_lock:
    monitor._req["durations"] = [3000.0] * 30; monitor._req["count"] = 30
run(); al = alerts(kind="slow_response", status="open")
ok(len(al) == 1 and al[0].severity == "warning", "応答時間（遅いほうから5%）3000ミリ秒 → 警告（初期値 2000）")
reset()
with ctx():
    for i in range(20):
        db.session.add(OpsMetric(measured_at=datetime.utcnow() - timedelta(hours=i + 1), source="server", key="req_count", value=10))
    db.session.commit()
with monitor._req_lock: monitor._req["count"] = 400
run(); ok(len(alerts(kind="request_spike", status="open")) == 1, "ふだん10件/5分のところ400件 → アクセス急増の警告")
ok(state("server").status in ("warning", "critical"), "サーバーの状態も「警告」以上になる")

print("【実際のこのパソコンでの簡易測定】")
reset(); run()
with ctx():
    vals = {r.key: r.value for r in OpsMetric.query.filter_by(source="server").all()}
print("    メモリ使用量:", monitor.mb(vals.get("mem_used_bytes")), " 上限:", monitor.mb(vals.get("mem_limit_bytes")), " このプロセス:", monitor.mb(vals.get("proc_rss_bytes")), " CPU:", vals.get("cpu_pct"))
ok(vals.get("mem_used_bytes") is not None and vals.get("proc_rss_bytes") is not None, "メモリ（コンテナ全体・このプロセス）が測れた")
ok(vals.get("cpu_pct") is None, "CPU は初回の点検では出さない（前回との差が必要）")

print("【点検の重複防止】")
reset()
with ctx():
    from sqlalchemy.orm import Session
    with Session(db.engine) as s:
        monitor._ensure_rows(s)
        a1 = monitor._claim(s, "db", False); a2 = monitor._claim(s, "db", False)
ok(a1 and not a2, "同じ点検を2つのプロセスが同時に取ろうとしても、片方だけ")
reset(); n_before = 0
H._cache["at"] = 0; c.get("/healthz"); time.sleep(2)
with ctx(): n1 = OpsMetric.query.filter_by(key="db_bytes").count()
for i in range(30):
    H._cache["at"] = 0; c.get("/healthz")
time.sleep(2)
with ctx(): n2 = OpsMetric.query.filter_by(key="db_bytes").count()
print("    データベースの点検の回数：最初", n1, "→ 31回のあと", n2)
ok(n1 == 1 and n2 == 1, "/healthz を31回開いても、データベースの点検は1回だけ（1時間に1回）")
r = c.get("/healthz"); ok(r.get_data(as_text=True) in ("ok", "ng") and len(r.get_data()) <= 2, "/healthz は今までどおり ok／ng だけ")

print("【点検が古いとき・記録の整理】")
with ctx():
    s_ = db.session.get(OpsCheckState, "server"); s_.status = "ok"; s_.last_ok_at = datetime.utcnow() - timedelta(hours=2); db.session.commit()
t = c.get("/admin/ops").get_data(as_text=True)
ok("点検が古い" in t and "しばらく点検ができていません" in t, "点検が古くなったら、その状態を表示")
reset()
with ctx():
    now = datetime.utcnow()
    db.session.add(OpsMetric(measured_at=now - timedelta(days=8), source="server", key="cpu_pct", value=1))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=6), source="server", key="cpu_pct", value=1))
    for h in range(5):
        db.session.add(OpsMetric(measured_at=(now - timedelta(days=40)).replace(hour=1 + h), source="db", key="db_bytes", value=h))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=401), source="db", key="db_bytes", value=9))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=10), source="db", key="db_bytes", value=7))
    db.session.add(OpsMetric(measured_at=now - timedelta(days=10, hours=1), source="db", key="db_bytes", value=8))
    db.session.commit()
    from sqlalchemy.orm import Session
    with Session(db.engine) as s: monitor.thin_metrics(s)
    cpu = OpsMetric.query.filter_by(key="cpu_pct").count()
    old40 = OpsMetric.query.filter(OpsMetric.key == "db_bytes", OpsMetric.measured_at < now - timedelta(days=30), OpsMetric.measured_at > now - timedelta(days=400)).count()
    old401 = OpsMetric.query.filter(OpsMetric.measured_at < now - timedelta(days=400)).count()
    recent = OpsMetric.query.filter(OpsMetric.key == "db_bytes", OpsMetric.measured_at > now - timedelta(days=30)).count()
    cpu_day = OpsMetric.query.filter_by(key="cpu_pct", source="server_day").count()
ok(cpu == 2 and cpu_day == 1, "負荷の記録は7日より古いものを1日1件にまとめる（7日以内はそのまま）")
ok(old40 == 1, "30日より古い容量の記録は1日1件に間引く（5件→1件）")
ok(old401 == 0 and recent == 2, "400日より古いものは削除・30日以内はそのまま")

print("【管理画面】")
reset(); run()
t = c.get("/admin/ops").get_data(as_text=True)
for need in ["容量・負荷", "データベースの容量", "Cloudinary（画像置き場）の利用量", "サーバーの負荷", "簡易測定値", "取得不能", "今すぐ点検", "上限に達するまで（推定）"]:
    ok(need in t, "画面に「%s」" % need)
form = {"alert_email": "ops@example.com", "error_threshold": "5", "error_window_minutes": "10", "daily_mail_limit": "20",
        "critical_daily_mail_limit": "50", "resend_hours_warning": "6", "resend_hours_critical": "1", "resolve_minutes": "30",
        "db_limit_mb": "1024", "cloudinary_credit_limit": "", "usage_warn_pct": "70", "usage_crit_pct": "90", "mem_warn_pct": "85",
        "mem_crit_pct": "95", "cpu_warn_pct": "85", "cpu_crit_pct": "95", "resp_warn_ms": "2000", "resp_crit_ms": "5000",
        "spike_factor": "5", "spike_min_requests": "300"}
r = c.post("/admin/ops/settings", data=form)
with ctx(): st = core.settings_dict()
ok(r.status_code == 302 and st["db_limit_mb"] == 1024 and st["usage_warn_pct"] == 70 and st["cloudinary_credit_limit"] is None, "容量の上限と基準を画面から変更できる")
bad = dict(form, usage_warn_pct="96")
ok(c.post("/admin/ops/settings", data=bad).status_code == 400, "警告の基準が緊急より大きいときは保存しない")
r = c.post("/admin/ops/check-now", follow_redirects=True); ok("点検しました" in r.get_data(as_text=True), "「今すぐ点検」が動く")
print("\n結果: %d / %d 合格" % (sum(res), len(res)))
