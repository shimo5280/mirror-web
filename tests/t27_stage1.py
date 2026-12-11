import sys, os, re, logging
from datetime import datetime, timedelta
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import app as appmod
app = appmod.app
from extensions import db
from models import User
from common.models import ApiToken, RetiredMemberId
from common import tokens
import account, feedback_notify
feedback_notify._run_in_background = lambda f, *a: f(*a)
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m)
J = lambda r: r.get_json() or {}
def bearer(t): return {"Authorization": "Bearer " + t}

c = app.test_client()   # CSRF は本番と同じく有効のまま
print("【ログインAPI】")
r = c.post("/api/v1/auth/login", json={"email": "A@Example.com", "password": "apass1234", "device_name": "iPhone 15"})
d = J(r); ta = d.get("token", "")
ok(r.status_code == 200 and ta.startswith("mrt_") and d["token_type"] == "Bearer", "正しいメール・パスワードで合言葉が発行される（CSRFの合言葉なしでも通る）")
ok(d["member"]["member_id"] == 1 and d["member"]["email"] == "a@example.com" and "password" not in str(d), "会員ID（users.id=1）が返り、パスワード等の秘密は返さない")
with app.app_context():
    row = ApiToken.query.first()
    ok(row.token_hash != ta and len(row.token_hash) == 64 and ta not in str([row.token_hash]), "サーバーには合言葉のハッシュだけが保存される")
    ok(row.device_name == "iPhone 15", "端末名が記録される")
r = c.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrongpass1"})
ok(r.status_code == 401 and J(r)["error"]["code"] == "invalid_credentials", "パスワード違いは401")
r2 = c.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrongpass1"})
ok(J(r)["error"] == J(r2)["error"], "登録されていないメールでも同じ返事（存在を悟られない）")
r = c.post("/api/v1/auth/login", data="email=a@example.com")
ok(r.status_code == 400, "JSON以外は断る")

print("【会員の確認（/me）】")
r = c.get("/api/v1/me", headers=bearer(ta)); ok(r.status_code == 200 and J(r)["member"]["member_id"] == 1, "合言葉で会員ID 1 と分かる")
ok(c.get("/api/v1/me").status_code == 401, "合言葉なしは401")
ok(c.get("/api/v1/me", headers=bearer(ta[:-2] + "xx")).status_code == 401, "書き換えた合言葉は401")
ok(c.get("/api/v1/me", headers=bearer("mrt_" + "a" * 43)).status_code == 401, "でたらめな合言葉は401")
ok(c.get("/api/v1/me", headers={"Authorization": ta}).status_code == 401, "Bearer 形式でなければ401")
r = c.get("/api/v1/me?member_id=2&user_id=2", headers=dict(bearer(ta), **{"X-Member-Id": "2", "X-User-Id": "2"}))
ok(J(r)["member"]["member_id"] == 1, "会員ID 2 を指定しても、会員ID 1 のまま（なりすまし不可）")
r = c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bpass1234"}); tb = J(r)["token"]
ok(J(c.get("/api/v1/me", headers=bearer(tb)))["member"]["member_id"] == 2, "別の会員の合言葉では、その会員（ID 2）になる")
ok(ta != tb, "合言葉は会員・端末ごとに別")

print("【Web版との切り分け】")
w = app.test_client()
with app.test_request_context():
    pass
r = w.post("/auth/login", data={"email": "a@example.com", "password": "apass1234"})
ok(r.status_code == 400, "Web版のログインは今までどおりCSRFの合言葉が必要（無いと400）")
app.config["WTF_CSRF_ENABLED"] = False
r = w.post("/auth/login", data={"email": "a@example.com", "password": "apass1234"})
ok(r.location.endswith("/smartphone"), "Web版のログインは今までどおり（クッキー）")
ok(w.get("/api/v1/me").status_code == 401, "Web版のクッキーだけでは、アプリ用の入口は使えない")
ok(w.get("/api/storage-owner").get_json()["ownerKey"].endswith(":user:1"), "Web版の /api/storage-owner は会員1の印（第2段階の新しい形）")
x = app.test_client()
r = x.get("/smartphone-closet", headers=bearer(ta))
ok(r.status_code == 302 and "/auth/login" in r.location, "合言葉ではWeb版の会員画面には入れない（Web版はクッキーのみ）")
app.config["WTF_CSRF_ENABLED"] = True

print("【ログアウト・期限】")
r = c.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "apass1234", "device_name": "Android"}); ta2 = J(r)["token"]
ok(c.post("/api/v1/auth/logout", headers=bearer(ta2)).status_code == 200, "ログアウトできる")
ok(c.get("/api/v1/me", headers=bearer(ta2)).status_code == 401, "ログアウトした合言葉は使えない")
ok(c.get("/api/v1/me", headers=bearer(ta)).status_code == 200, "ほかの端末（同じ会員）はログインしたまま")
with app.app_context():
    row = ApiToken.query.filter_by(user_id=1).first(); row.expires_at = datetime.utcnow() - timedelta(seconds=1); db.session.commit()
ok(c.get("/api/v1/me", headers=bearer(ta)).status_code == 401, "期限切れの合言葉は使えない")
r = c.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "apass1234"}); ta = J(r)["token"]
with app.app_context():
    row = ApiToken.query.filter_by(user_id=1).first(); row.last_used_at = datetime.utcnow() - timedelta(days=2); old = row.expires_at - timedelta(days=5); row.expires_at = old; db.session.commit()
c.get("/api/v1/me", headers=bearer(ta))
with app.app_context():
    row = ApiToken.query.filter_by(user_id=1).first(); ok(row.expires_at > datetime.utcnow() + timedelta(days=29), "使うと期限が30日に延びる")
for i in range(12):
    c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bpass1234", "device_name": "d%d" % i})
with app.app_context():
    ok(ApiToken.query.filter_by(user_id=2).count() == tokens.MAX_TOKENS_PER_MEMBER, "1人の端末は10台まで（古いものから無効）")

print("【失敗が続いたときの停止（Web版と共有）】")
for i in range(5): c.post("/api/v1/auth/login", json={"email": "c@example.com", "password": "nope12345"})
r = c.post("/api/v1/auth/login", json={"email": "c@example.com", "password": "cpass1234"})
ok(r.status_code == 429 and J(r)["error"]["code"] == "locked", "5回続けて失敗すると、正しいパスワードでもしばらく止まる")
app.config["WTF_CSRF_ENABLED"] = False
r = app.test_client().post("/auth/login", data={"email": "c@example.com", "password": "cpass1234"}, follow_redirects=True)
ok("しばらくログインできません" in r.get_data(as_text=True), "Web版のログインも同じく止まる（回数を共有）")
app.config["WTF_CSRF_ENABLED"] = True

print("【パスワード変更・退会で合言葉を無効に】")
app.config["WTF_CSRF_ENABLED"] = False
r = c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bpass1234"}); tb = J(r)["token"]
wb = app.test_client(); wb.post("/auth/login", data={"email": "b@example.com", "password": "bpass1234"})
wb.post("/auth/change-password", data={"current_password": "bpass1234", "password": "bnewpass12", "password_confirm": "bnewpass12"})
with app.app_context(): ok(User.query.get(2).check_password("bnewpass12"), "Web版でパスワードを変更した")
ok(c.get("/api/v1/me", headers=bearer(tb)).status_code == 401, "パスワードを変えると、アプリの合言葉はすべて無効")
r = c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bnewpass12"}); tb = J(r)["token"]
links = []
class H(logging.Handler):
    def emit(self, rec):
        m = re.search(r"(/auth/reset-password/\S+)", rec.getMessage())
        if m: links.append(m.group(1))
logging.getLogger("mirror.account").addHandler(H())
app.test_client().post("/auth/forgot-password", data={"email": "b@example.com"})
app.test_client().post(links[-1], data={"password": "bnewer1234", "password_confirm": "bnewer1234"})
ok(c.get("/api/v1/me", headers=bearer(tb)).status_code == 401, "パスワード再設定でも、アプリの合言葉はすべて無効")
r = c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bnewer1234"}); tb = J(r)["token"]
ok(J(r)["member"]["member_id"] == 2, "パスワードを変えても会員IDは 2 のまま")
with app.app_context():
    u = User.query.get(2); u.email = "b2@example.com"; db.session.commit()
ok(J(c.get("/api/v1/me", headers=bearer(tb)))["member"]["member_id"] == 2, "メールアドレスを変えても会員IDは 2 のまま")
with app.app_context():
    u = User.query.get(2); u.email = "b@example.com"; db.session.commit()
wb = app.test_client(); wb.post("/auth/login", data={"email": "b@example.com", "password": "bnewer1234"})
wb.post("/auth/withdraw", data={"password": "bnewer1234", "confirm": "on", "agree": "on"})
with app.app_context(): ok(account.withdrawn_at(2) is not None, "Web版で退会の手続きをした")
ok(c.get("/api/v1/me", headers=bearer(tb)).status_code == 401, "退会すると、アプリの合言葉はすべて無効")
r = c.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "bnewer1234"})
ok(r.status_code == 403 and J(r)["error"]["code"] == "withdrawn", "退会の手続き中はアプリでログインできない")

print("【会員IDを再利用しない】")
with app.app_context():
    # いちばん大きい番号の会員（3）を作り、完全削除する
    top = User(email="z@example.com", auth_provider="email"); top.set_password("zpass1234"); db.session.add(top); db.session.commit()
    zid = top.id
    ok(zid == 4, "新しい会員に、次の番号（4）が発行される")
    account.purge_user(zid)
    ok(User.query.get(zid) is None and RetiredMemberId.query.get(zid) is not None, "完全削除した会員の番号（4）を「使い終わった番号」に記録")
    n = User(email="new@example.com", auth_provider="email"); n.set_password("npass1234"); db.session.add(n); db.session.commit()
    ok(n.id == 5, "次の新しい会員は 4 ではなく 5（再利用しない）　実際：%s" % n.id)
    account.purge_user(2)
    ok(RetiredMemberId.query.get(2) is not None and ApiToken.query.filter_by(user_id=2).count() == 0, "退会後の完全削除で、番号の記録と合言葉の削除")
    ok(User.query.get(1) is not None and User.query.get(3) is not None, "ほかの会員は残っている")
print("\n結果: %d / %d 合格" % (sum(res), len(res)))
