import sys, os, re, logging
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import app as appmod
app = appmod.app; app.config["WTF_CSRF_ENABLED"] = False
import feedback_notify
import auth
from extensions import db
from models import User
from identity_models import PendingRegistration
feedback_notify._run_in_background = lambda f, *a: f(*a)
links = {"verify": [], "reset": []}
class H(logging.Handler):
    def emit(self, r):
        m = r.getMessage()
        for k, pat in (("verify", r"(http\S+/auth/verify-email/\S+)"), ("reset", r"(http\S+/auth/reset-password/\S+)")):
            x = re.search(pat, m)
            if x: links[k].append(x.group(1).split("localhost", 1)[1])
for n in ("mirror.registration", "mirror.account"): logging.getLogger(n).addHandler(H())
res = []
def ok(c, msg): res.append(c); print(("OK  " if c else "NG  ") + msg)
def consent(c): c.post("/auth/register/consent", data={"agree_terms": "on", "agree_privacy": "on", "terms_version": auth.CURRENT_TERMS_VERSION})

print("【既存会員】")
with app.app_context():
    ok(User.query.count() == 2, "既存会員2人が残っている")
c = app.test_client()
r = c.post("/auth/login", data={"email": "old@example.com", "password": "oldpass123"})
ok(r.status_code == 302 and r.location.endswith("/smartphone"), "既存会員（案内済み）がログインできる → いつもの画面へ")
r = c.get("/smartphone"); ok(r.status_code == 200, "ログイン後の画面が開く")
c.post("/auth/logout")
r = app.test_client().post("/auth/login", data={"email": "first@example.com", "password": "firstpass1"})
ok("/auth/onboarding" in r.location, "既存会員（案内まだ）はログイン後にルナの案内所へ")
r = app.test_client().post("/auth/login", data={"email": "old@example.com", "password": "wrongpass1"})
ok("/auth/login" in r.location, "まちがったパスワードではログインできない")

print("【新規登録・仮登録】")
n = app.test_client(); consent(n)
r = n.get("/auth/register"); body = r.get_data(as_text=True)
ok(r.status_code == 200 and 'name="password"' not in body and 'name="email"' in body, "同意後の登録画面はメールアドレスだけ")
r = n.post("/auth/register", data={"email": "Newbie@Example.com"})
ok(r.location.endswith("/auth/register/sent"), "仮登録 → 確認メールを送りました の画面")
with app.app_context():
    p = PendingRegistration.query.filter_by(email="newbie@example.com").first()
    ok(p is not None and p.password_hash is None, "仮登録表に1行（パスワードは保存しない）")
    ok(User.query.filter_by(email="newbie@example.com").first() is None, "まだ会員にはなっていない")
ok(len(links["verify"]) == 1, "認証リンクが1つ作られた（メール未設定なのでログに出る）")

print("【メール認証・パスワード設定・本登録】")
r = n.get(links["verify"][0]); b = r.get_data(as_text=True)
ok(r.status_code == 200 and "newbie@example.com" in b and 'name="password"' in b, "リンクを開くと、パスワードを決める画面")
r = n.post(links["verify"][0], data={"password": "short", "password_confirm": "short"})
ok("/auth/verify-email/" in r.location, "8文字未満は断る")
r = n.post(links["verify"][0], data={"password": "newbie123", "password_confirm": "newbie124"})
ok("/auth/verify-email/" in r.location, "確認用と違うと断る")
r = n.post(links["verify"][0], data={"password": "newbie123", "password_confirm": "newbie123"})
ok(r.location.endswith("/auth/login"), "本登録 → ログイン画面へ")
with app.app_context():
    u = User.query.filter_by(email="newbie@example.com").first()
    ok(u is not None and u.email_verified_at is not None and not u.onboarding_completed, "会員になった（メール確認済み・案内まだ）")
    ok(PendingRegistration.query.filter_by(email="newbie@example.com").first() is None, "仮登録は消えた")
r = n.post(links["verify"][0], data={"password": "again1234", "password_confirm": "again1234"})
ok(r.status_code == 400, "同じリンクは2回使えない")

print("【ログイン後のルナ案内所】")
r = n.post("/auth/login", data={"email": "newbie@example.com", "password": "newbie123"})
ok("/auth/onboarding" in r.location, "新しい会員はログイン後にルナの案内所へ")
r = n.get("/auth/onboarding"); ok(r.status_code == 200, "ルナの案内所が開く")
n.post("/auth/logout")

print("【二重登録の防止】")
d = app.test_client(); consent(d); k = len(links["verify"])
r = d.post("/auth/register", data={"email": "old@example.com"}, follow_redirects=True)
ok("すでに登録されています" in r.get_data(as_text=True), "登録済みのメールアドレスは断る（既存の会員）")
consent(d)
r = d.post("/auth/register", data={"email": "newbie@example.com"}, follow_redirects=True)
ok("すでに登録されています" in r.get_data(as_text=True), "登録済みのメールアドレスは断る（いま本登録した会員）")
with app.app_context():
    ok(PendingRegistration.query.filter(PendingRegistration.email.in_(["old@example.com", "newbie@example.com"])).count() == 0 and len(links["verify"]) == k, "仮登録もメールも作らない")
    ok(User.query.filter_by(email="newbie@example.com").count() == 1, "会員は1人のまま")
# 仮登録中に第三者が同じメールで登録し直す
a = app.test_client(); consent(a); a.post("/auth/register", data={"email": "target@example.com"})
with app.app_context(): nonce = PendingRegistration.query.filter_by(email="target@example.com").first().token_nonce
x = app.test_client(); consent(x); x.post("/auth/register", data={"email": "target@example.com", "password": "attacker99", "password_confirm": "attacker99"})
with app.app_context():
    p = PendingRegistration.query.filter_by(email="target@example.com").first()
    ok(p.password_hash is None and p.token_nonce == nonce, "仮登録中に第三者が登録し直しても、パスワードは入らず、持ち主のリンクも変わらない")

print("【パスワード再設定】")
f = app.test_client()
r = f.post("/auth/forgot-password", data={"email": "old@example.com"})
ok(r.status_code == 200 and len(links["reset"]) == 1, "再設定のリンクが作られた")
r2 = f.post("/auth/forgot-password", data={"email": "nobody@example.com"})
ok(r.get_data(as_text=True) == r2.get_data(as_text=True), "登録の有無にかかわらず同じ表示")
r = f.post(links["reset"][0], data={"password": "oldnew1234", "password_confirm": "oldnew1234"})
ok(r.location.endswith("/auth/login"), "新しいパスワードを決めた → ログイン画面へ")
r = f.post("/auth/login", data={"email": "old@example.com", "password": "oldnew1234"})
ok(r.location.endswith("/smartphone"), "新しいパスワードでログインできる")
r = app.test_client().post("/auth/login", data={"email": "old@example.com", "password": "oldpass123"})
ok("/auth/login" in r.location, "古いパスワードではログインできない")
r = app.test_client().post(links["reset"][0], data={"password": "again12345", "password_confirm": "again12345"})
ok(r.status_code == 400, "再設定リンクは2回使えない")
# 新しい会員もパスワード再設定できる
f.post("/auth/logout")
app.test_client().post("/auth/forgot-password", data={"email": "newbie@example.com"})
ok(len(links["reset"]) == 2, "メール認証で登録した会員も再設定できる")

print("\n結果: %d / %d 合格" % (sum(res), len(res)))
