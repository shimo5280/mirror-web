import sys, os, re, time, logging
from datetime import datetime, timedelta
D = sys.argv[1]; sys.path.insert(0, D); os.chdir(D)
# 本番と同じ「メールを送る環境」にするが、実際の送信は差し替える
os.environ["OPS_ALERT_MAIL"] = "1"; os.environ["OPS_ENV_NAME"] = "検証"
os.environ["MAIL_USERNAME"] = "sender@example.com"; os.environ["MAIL_PASSWORD"] = "dummy"
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False
app.config["PROPAGATE_EXCEPTIONS"] = False
import feedback_notify
from extensions import db
from ops import core, sanitize
from ops.models import OpsAlert, OpsEvent, OpsMailLog, OpsSettings
from models import AdminUser
from common.models import ApiToken
import hashlib

SENT = []; FAIL = {"on": False}
def fake_send(to, subject, body):
    SENT.append((to, subject, body))
    return "メールを送れませんでした（SMTPServerDisconnected）。" if FAIL["on"] else None
feedback_notify.send_mail = fake_send
feedback_notify._run_in_background = lambda f, *a: f(*a)

def boom():
    raise RuntimeError("テスト用のエラー user@example.com https://x.example/?t=abc postgres://u:p@h/db mrt_ABCDEFGHIJKLMNOPQRSTUVWX 192.168.0.1")
app.add_url_rule("/__boom", "boom", boom)

res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
def alerts(**kw):
    with app.app_context():
        return OpsAlert.query.filter_by(**kw).all()
def sweep():
    with app.app_context(): core.sweep(force=True)
def reset():
    with app.app_context():
        for M in (OpsEvent, OpsAlert, OpsMailLog): M.query.delete()
        db.session.commit()
    SENT.clear(); core._state["last_sweep"] = 0; core._state["emergency"].clear()

c = app.test_client()
with app.app_context():
    a = AdminUser(username="boss"); a.set_password("adminpass123"); db.session.add(a)
    s = OpsSettings(id=1, alert_email="ops@example.com", error_threshold=5, error_window_minutes=10,
                    daily_mail_limit=20, critical_daily_mail_limit=50, resend_hours_warning=6,
                    resend_hours_critical=1, resolve_minutes=30)
    db.session.add(s); db.session.commit()

print("【外部監視の入口 /healthz】")
r = c.get("/healthz"); ok(r.status_code == 200 and r.get_data(as_text=True) == "ok" and r.headers["Cache-Control"] == "no-store", "正常なら 200「ok」だけを返す")
ok(c.head("/healthz").status_code == 200, "HEAD でも確認できる")
import ops.health as H
calls = {"n": 0}; orig = H._check
def counted():
    calls["n"] += 1; return orig()
H._check = counted; H._cache["at"] = 0
for i in range(50): c.get("/healthz")
ok(calls["n"] == 1, "50回続けて開かれても、点検は1回だけ（30秒間は前の結果）")
H._check = orig

print("【通常のエラー：10分間に5件で警告】")
reset()
for i in range(4): c.get("/__boom")
ok(alerts() == [] and not SENT, "4件ではまだ警告にしない（記録だけ）")
with app.app_context(): ok(OpsEvent.query.count() == 4, "エラーは4件記録された")
r = c.get("/__boom"); ok(r.status_code == 500, "利用者への返事は今までどおり（500）")
al = alerts(status="open"); ok(len(al) == 1 and al[0].count == 5 and al[0].severity == "warning", "5件目で警告になった（回数5・警告）")
ok(len(SENT) == 1 and SENT[0][0] == "ops@example.com", "警告メールを1通、通知先に送った")
subj, body = SENT[0][1], SENT[0][2]
ok(subj.startswith("【ミラー・警告・検証】"), "件名に緊急度と環境（検証）が入る：" + subj)
for need in ["■ 発生日時", "■ 異常が発生した機能・システム", "■ 異常の内容", "■ 現在の状況", "■ 緊急度", "■ 推奨される対応", "■ 調査用の情報", "原因はまだ分かっていません"]:
    ok(need in body, "本文に「%s」がある" % need)
ok("user@example.com" not in body and "postgres://" not in body and "mrt_ABC" not in body and "192.168.0.1" not in body and "abc" not in body.split("エラーの説明")[1][:200],
   "本文にメールアドレス・接続先・合言葉・IPは入らない（伏せ字）")
with app.app_context():
    ok(all("user@example.com" not in (e.message or "") for e in OpsEvent.query.all()), "記録にもメールアドレスは残らない")
for i in range(10): c.get("/__boom")
ok(len(SENT) == 1 and alerts(status="open")[0].count == 15, "続けて起きても、同じ警告はメールせず回数だけ増える（15回）")

print("【再通知・復旧通知】")
with app.app_context():
    a = OpsAlert.query.filter_by(status="open").first(); a.last_mail_at = datetime.utcnow() - timedelta(hours=7); db.session.commit()
sweep()
with app.app_context(): pass
ok(len(SENT) == 2 and "続いています" in SENT[1][2], "6時間たっても続いていれば再通知（警告）")
with app.app_context():
    a = OpsAlert.query.filter_by(status="open").first(); a.last_at = datetime.utcnow() - timedelta(minutes=31); db.session.commit()
sweep()
ok(alerts(status="open") == [] and len(alerts(status="resolved")) == 1, "30分新しい発生が無ければ「解消」")
ok(len(SENT) == 3 and "【ミラー・経過・検証】" in SENT[2][1] and "新たな異常は検知されていません" in SENT[2][1], "30分発生が無ければ「新たな異常は検知されていません」と通知（変更31の仕様）")
sweep(); ok(len(SENT) == 3, "復旧通知は1回だけ")

print("【緊急：1件でもすぐ通知】")
reset()
for i in range(5):
    c.post("/admin/login", data={"username": "boss", "password": "wrong-%d" % i})
al = alerts(status="open")
ok(len(al) == 1 and al[0].kind == "admin_login_locked" and al[0].severity == "critical", "管理者ログインが止まったら、緊急の警告")
ok(len(SENT) == 1 and SENT[0][1].startswith("【ミラー・緊急・検証】"), "1件でもすぐメール（緊急）")
import admin as adminmod; adminmod._FAILED.clear()
reset()
with app.app_context():
    raw = "mrt_" + "Z" * 43
    db.session.add(ApiToken(user_id=999, token_hash=hashlib.sha256(raw.encode()).hexdigest(), created_at=datetime.utcnow(),
                            last_used_at=datetime.utcnow(), expires_at=datetime.utcnow() + timedelta(days=1)))
    db.session.commit()
r = c.get("/api/v1/me", headers={"Authorization": "Bearer " + raw})
ok(r.status_code == 401, "存在しない会員を指す合言葉はログインさせない（今までどおり401）")
al = alerts(status="open"); ok(len(al) == 1 and al[0].kind == "data_integrity" and len(SENT) == 1, "会員データの矛盾は、緊急ですぐ通知")
ok("999" not in SENT[0][2], "メールに会員IDなどは書かない")

print("【会員ログインの一時停止の多発】")
reset()
for n in range(5):
    for i in range(5):
        c.post("/api/v1/auth/login", json={"email": "victim%d@example.com" % n, "password": "x%d" % i})
al = alerts(status="open")
ok(len(al) == 1 and al[0].kind == "member_login_locked" and al[0].count == 5, "5人分の一時停止が10分以内に起きたら警告")
ok("victim" not in SENT[0][2] and all("victim" not in (e.message or "") for e in []), "メールに会員のメールアドレスは入らない")

print("【メール送信の失敗（Gmailの障害）と /healthz】")
reset(); FAIL["on"] = True
logging.getLogger("mirror.registration").error("メール確認のメールの送信に失敗しました: %s", "メールを送れませんでした（SMTPAuthenticationError）。")
al = alerts(status="open"); ok(len(al) == 1 and al[0].kind == "mail_failed", "メール送信の失敗は、すぐ警告（既存のログから拾う）")
with app.app_context():
    ok(OpsMailLog.query.order_by(OpsMailLog.id.desc()).first().status == "failed", "警告メール自体も送れなかったことを記録")
H._cache["at"] = 0; r = c.get("/healthz")
ok(r.status_code == 503 and r.get_data(as_text=True) == "ng", "警告メールが届かない状態なので、/healthz は「ng」（外部監視が気づける）")
FAIL["on"] = False
with app.app_context():
    a = OpsAlert.query.filter_by(status="open").first(); a.last_at = datetime.utcnow() - timedelta(minutes=31); db.session.commit()
sweep()
H._cache["at"] = 0; ok(c.get("/healthz").status_code == 200, "解消して復旧通知が送れたら、/healthz は「ok」に戻る")

print("【データベースの障害】")
reset()
from sqlalchemy.exc import OperationalError
import sqlalchemy.orm
RealSession = H.Session
class BadSession:
    def __init__(self, *a, **k): pass
    def __enter__(self): raise OperationalError("SELECT 1", {}, Exception("could not connect to server: postgres://u:p@h/db"))
    def __exit__(self, *a): return False
H.Session = BadSession; core.Session = BadSession; H._cache["at"] = 0
r = c.get("/healthz")
ok(r.status_code == 503 and r.get_data(as_text=True) == "ng", "データベースにつながらないと、/healthz は「ng」（詳細は出さない）")
ok(len(SENT) == 1 and "データベースにつながりません" in SENT[0][1] and "直接送っています" in SENT[0][2], "記録できなくても、緊急メールを直接送った")
ok("postgres://" not in SENT[0][2], "緊急メールにも接続先の文字列は入らない")
H._cache["at"] = 0; c.get("/healthz")
ok(len(SENT) == 1, "同じ緊急メールは1時間に1通まで")
H.Session = RealSession; core.Session = RealSession

print("【1日の上限と、緊急が埋もれないこと】")
reset()
with app.app_context():
    s = db.session.get(OpsSettings, 1); s.daily_mail_limit = 2; s.error_threshold = 1; db.session.commit()
with app.app_context():
    for i in range(4): core.record("server_error", "/画面%d" % i, "RuntimeError", "x")
warn_sent = [x for x in SENT if "警告" in x[1] and "上限" not in x[1]]
cap = [x for x in SENT if "上限に達しました" in x[1]]
ok(len(warn_sent) == 2 and len(cap) == 1, "通常の警告は24時間で2通まで、上限の知らせは1通だけ")
with app.app_context(): core.record("admin_login_locked")
ok(SENT[-1][1].startswith("【ミラー・緊急"), "通常の上限に達していても、緊急は別枠で届く")
with app.app_context():
    s = db.session.get(OpsSettings, 1); s.daily_mail_limit = 20; s.error_threshold = 5; db.session.commit()

print("【古い記録の削除（30日）】")
reset()
with app.app_context():
    db.session.add(OpsEvent(occurred_at=datetime.utcnow() - timedelta(days=31), kind="server_error", area="old", severity="warning"))
    db.session.add(OpsEvent(occurred_at=datetime.utcnow() - timedelta(days=29), kind="server_error", area="new", severity="warning"))
    db.session.commit()
sweep()
with app.app_context(): ok([e.area for e in OpsEvent.query.all()] == ["new"], "30日より古いエラー記録だけ消えた")

print("【テスト中は送らない（誤送信防止）】")
reset(); app.testing = True
with app.app_context():
    s = db.session.get(OpsSettings, 1); s.error_threshold = 1; db.session.commit()
    core.record("server_error", "/test", "RuntimeError", "x")
    ok(not SENT and OpsMailLog.query.first().status == "skipped", "app.testing のときは送らず「送らなかった」と記録")
    s = db.session.get(OpsSettings, 1); s.error_threshold = 5; db.session.commit()
app.testing = False
os.environ.pop("OPS_ALERT_MAIL"); os.environ.pop("RENDER", None)
with app.app_context(): ok(core.mail_allowed() is False, "手元のパソコン（RENDERなし・OPS_ALERT_MAILなし）では送らない")
os.environ["RENDER"] = "true"
with app.app_context(): ok(core.mail_allowed() is True, "Render 上では送る")
os.environ["OPS_ALERT_MAIL"] = "0"
with app.app_context(): ok(core.mail_allowed() is False, "Render 上でも OPS_ALERT_MAIL=0 なら送らない")
os.environ["OPS_ALERT_MAIL"] = "1"; os.environ.pop("RENDER")

print("【管理画面】")
reset()
ok(c.get("/admin/ops").status_code == 302, "管理者ログインしていなければ入れない")
with c.session_transaction() as sess:
    with app.app_context(): sess["admin_user_id"] = AdminUser.query.first().id
with app.app_context(): core.record("admin_login_locked")
r = c.get("/admin/ops"); t = r.get_data(as_text=True)
ok(r.status_code == 200 and "現在発生している異常" in t and "管理者ログインで失敗が続いた" in t and "緊急" in t, "未解消の異常・緊急度が表示される")
ok("最後にメール送信に成功した日時" in t and "日本時間" in t, "最後に送信に成功した日時が表示される")
r = c.post("/admin/ops/settings", data={"alert_email": "new@example.com", "error_threshold": "3", "error_window_minutes": "15",
           "daily_mail_limit": "10", "critical_daily_mail_limit": "40", "resend_hours_warning": "4", "resend_hours_critical": "1", "resolve_minutes": "20"})
with app.app_context(): st = core.settings_dict()
ok(r.status_code == 302 and st["alert_email"] == "new@example.com" and st["error_threshold"] == 3 and st["error_window_minutes"] == 15, "通知先と警告基準を管理画面から変更できる")
r = c.post("/admin/ops/settings", data={"alert_email": "bad", "error_threshold": "0", "error_window_minutes": "15", "daily_mail_limit": "10",
           "critical_daily_mail_limit": "40", "resend_hours_warning": "4", "resend_hours_critical": "1", "resolve_minutes": "20"})
ok(r.status_code == 400, "おかしな値は保存しない")
r = c.post("/admin/ops/test", follow_redirects=True); ok("テストメールを送りました" in r.get_data(as_text=True) and SENT[-1][0] == "new@example.com", "テスト送信ができる")
aid = alerts(status="open")[0].id
c.post("/admin/ops/alerts/%d/resolve" % aid); ok(alerts(status="open") == [], "手動で「解消済み」にできる")
r = c.get("/admin/home"); ok("運営管理" in r.get_data(as_text=True) and "未解消 0件" in r.get_data(as_text=True), "管理者ホームに運営管理の入口（未解消の件数つき）")
print("\n結果: %d / %d 合格" % (sum(res), len(res)))
for s_ in SENT[:0]: pass
