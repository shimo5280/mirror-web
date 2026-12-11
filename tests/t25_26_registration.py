import sys, os, re, logging, time
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
from datetime import datetime, timedelta
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False
app.config["TESTING"] = True
import feedback_notify, registration, identity, account, auth
from extensions import db
from models import User
from identity_models import PendingRegistration, UserIdentity

links = []
class H(logging.Handler):
    def emit(self, r):
        m = re.search(r"(http\S+/auth/verify-email/\S+)", r.getMessage())
        if m: links.append(m.group(1))
logging.getLogger("mirror.registration").addHandler(H())
feedback_notify._run_in_background = lambda f, *a: f(*a)  # 同期で
ok = lambda c, msg: print(("OK  " if c else "NG  ") + msg) or (c or sys.exit(1))
def path(l): return l.split("localhost", 1)[1]

def consent(c):
    c.post("/auth/register/consent", data={"agree_terms": "on", "agree_privacy": "on", "terms_version": auth.CURRENT_TERMS_VERSION})

with app.app_context():
    ok(User.query.filter_by(email="old@example.com").first() is not None, "既存会員が残っている")

c = app.test_client()
# 0. 同意なしでは登録できない（今までどおり）
r = c.post("/auth/register", data={"email": "new@example.com", "password": "newpass123", "password_confirm": "newpass123"})
ok(r.status_code == 302 and "/auth/register" in r.location, "同意前の登録は断る")
consent(c)
# 1. 仮登録
r = c.post("/auth/register", data={"email": "New@Example.com"})
ok(r.status_code == 302 and r.location.endswith("/auth/register/sent"), "仮登録 → 確認メール送信画面へ")
with app.app_context():
    ok(User.query.filter_by(email="new@example.com").first() is None, "仮登録の時点では users に入らない")
    p = PendingRegistration.query.filter_by(email="new@example.com").first()
    ok(p is not None and p.send_count == 1 and p.password_hash is None, "仮登録表に1行（パスワードは保存しない）・送信1回")
ok(len(links) == 1, "認証リンクが1つ出た（メール未設定なのでログへ）")
r = c.get("/auth/register/sent"); ok(r.status_code == 200 and "new@example.com" in r.get_data(as_text=True), "送信済み画面にメールアドレス")
# 未本登録ではログインできない
r = c.post("/auth/login", data={"email": "new@example.com", "password": "newpass123"})
ok("/auth/login" in r.location, "本登録前はログインできない")
# --- 攻撃：仮登録中に第三者が同じメールで登録し直す ---
atk = app.test_client(); consent(atk)
r = atk.post("/auth/register", data={"email": "new@example.com", "password": "attacker99", "password_confirm": "attacker99"})
ok(len(links) == 1, "第三者の登録し直し：60秒以内なので送らない")
with app.app_context():
    p2 = PendingRegistration.query.filter_by(email="new@example.com").first()
    ok(p2.password_hash is None and p2.token_nonce == p.token_nonce, "第三者の登録し直しでも、パスワードは入らず、持ち主のリンクも消えない")
r = c.get(path(links[0])); ok(r.status_code == 200, "持ち主の最初のリンクはまだ有効")
# 2. 再送：60秒以内は送らない
c.post("/auth/register/resend", data={"email": "new@example.com"})
ok(len(links) == 1, "60秒以内の再送は送らない")
# 60秒たった扱い
with app.app_context():
    p = PendingRegistration.query.filter_by(email="new@example.com").first()
    p.last_sent_at = datetime.utcnow() - timedelta(seconds=61); db.session.commit()
r = c.post("/auth/register/resend", data={"email": "new@example.com"})
ok(len(links) == 2 and r.location.endswith("/auth/register/sent"), "60秒後は再送できる")
# 古いリンクは使えない
r = c.get(path(links[0])); ok(r.status_code == 400, "再送前の古いリンクは無効")
# 書き換えたリンクは使えない
r = c.get(path(links[1])[:-3] + "abc"); ok(r.status_code == 400, "書き換えたリンクは無効")
# 3. 新しいリンク：開いただけでは本登録しない
r = c.get(path(links[1])); ok(r.status_code == 200 and "本登録する" in r.get_data(as_text=True) and 'name="password"' in r.get_data(as_text=True), "リンクを開くと、パスワード入力と本登録ボタン")
r = c.post(path(links[1]), data={"password": "short", "password_confirm": "short"}); ok("/auth/verify-email/" in r.location, "8文字未満は断る（リンクはそのまま）")
r = c.post(path(links[1]), data={"password": "newpass123", "password_confirm": "newpass999"}); ok("/auth/verify-email/" in r.location, "確認用と一致しないと断る")
with app.app_context():
    ok(User.query.filter_by(email="new@example.com").first() is None and PendingRegistration.query.filter_by(email="new@example.com").first() is not None, "入力ミスでは会員を作らず、仮登録も残る")
with app.app_context():
    ok(User.query.filter_by(email="new@example.com").first() is None, "開いただけでは本登録しない")
r = c.post(path(links[1]), data={"password": "newpass123", "password_confirm": "newpass123"})
ok(r.status_code == 302 and "/auth/login" in r.location, "本登録 → ログイン画面へ")
with app.app_context():
    u = User.query.filter_by(email="new@example.com").first()
    ok(u is not None and u.email_verified_at is not None and u.terms_agreed_version == auth.CURRENT_TERMS_VERSION and not u.onboarding_completed, "users に本登録（確認日時・規約同意つき）")
    ok(PendingRegistration.query.filter_by(email="new@example.com").first() is None, "仮登録は消えた")
# 再利用
r = c.post(path(links[1]), data={"password": "otherpass1", "password_confirm": "otherpass1"}); ok(r.status_code == 400, "同じリンクは2回使えない")
# 4. ログイン → 案内所へ（今までどおり）
r = c.post("/auth/login", data={"email": "new@example.com", "password": "newpass123"})
ok("/auth/onboarding" in r.location, "本登録後は、本人がリンク先で決めたパスワードでログインでき、案内所へ")
r = app.test_client().post("/auth/login", data={"email": "new@example.com", "password": "attacker99"}); ok("/auth/login" in r.location, "第三者が登録画面で入れたパスワードではログインできない")
with c.session_transaction() as s: ok(identity.RECENT_AUTH_KEY in s, "ログイン時に本人確認の時刻を記録")
c.post("/auth/logout")
# 既存会員のログイン（今までどおり）
c2 = app.test_client()
r = c2.post("/auth/login", data={"email": "old@example.com", "password": "oldpass123"})
ok("/auth/login" not in r.location, "既存会員（未確認のまま）も今までどおりログインできる")
# 5. 二重登録：登録済みメールは仮登録を作らない
c3 = app.test_client(); consent(c3)
n = len(links)
r = c3.post("/auth/register", data={"email": "old@example.com"}, follow_redirects=True)
ok("すでに登録されています" in r.get_data(as_text=True) and len(links) == n, "登録済みメールは今までどおり断り、メールは送らない")
with app.app_context():
    ok(PendingRegistration.query.filter_by(email="old@example.com").first() is None, "登録済みメールの仮登録は作らない")
# 仮登録中に別ルートで会員ができていた場合
consent(c3)
c3.post("/auth/register", data={"email": "race@example.com"})
race_link = links[-1]
with app.app_context():
    x = User(email="race@example.com", auth_provider="email"); x.set_password("zzzzzzzz1"); db.session.add(x); db.session.commit()
r = c3.post(path(race_link), data={"password": "racepass1", "password_confirm": "racepass1"}); ok("/auth/login" in r.location, "本登録時に同じメールの会員がいたら作らずログインへ")
with app.app_context():
    ok(User.query.filter_by(email="race@example.com").count() == 1, "会員は1人のまま")
# 6. 有効期限：期限切れのリンクは使えない・掃除で消える
consent(c3)
c3.post("/auth/register", data={"email": "late@example.com"})
late = links[-1]
with app.app_context():
    p = PendingRegistration.query.filter_by(email="late@example.com").first()
    p.expires_at = datetime.utcnow() - timedelta(seconds=1); db.session.commit()
r = c3.get(path(late)); ok(r.status_code == 400, "期限切れのリンクは無効")
with app.app_context():
    ok(registration.sweep_expired_pending(force=True) >= 1, "期限切れの仮登録を削除")
    ok(PendingRegistration.query.filter_by(email="late@example.com").first() is None, "削除された")
# 期限切れのあとに登録し直すと、作り直して送る
consent(c3); n=len(links)
c3.post("/auth/register", data={"email": "late2@example.com"})
with app.app_context():
    p = PendingRegistration.query.filter_by(email="late2@example.com").first()
    p.expires_at = datetime.utcnow() - timedelta(seconds=1); p.send_count = 5; db.session.commit()
consent(c3)
c3.post("/auth/register", data={"email": "late2@example.com"})
ok(len(links) == n + 2, "期限切れの仮登録は、登録し直すと作り直して送る")
# 署名の期限（24時間）
with app.app_context():
    with app.test_request_context():
        pend = registration.save_pending("sig@example.com", "1.0", datetime.utcnow())
        tok = registration.make_token(pend)
        orig = registration.VERIFY_MAX_AGE
        registration.VERIFY_MAX_AGE = -1
        ok(registration.pending_from_token(tok) is None, "署名の期限切れは無効")
        registration.VERIFY_MAX_AGE = orig
        ok(registration.pending_from_token(tok) is not None, "期限内は有効")
# 7. 1つの仮登録へは5通まで
with app.app_context():
    with app.test_request_context():
        p = PendingRegistration.query.filter_by(email="sig@example.com").first()
        sent = 0
        for i in range(8):
            p.last_sent_at = datetime.utcnow() - timedelta(seconds=61); db.session.commit()
            sent += registration.send_verification(p)
        ok(sent == registration.MAX_SENDS, "1つの仮登録へは%d通まで（実際 %d）" % (registration.MAX_SENDS, sent))
# 再送画面：存在しないメールでも同じ表示
c4 = app.test_client()
r1 = c4.post("/auth/register/resend", data={"email": "nobody@example.com"}).get_data(as_text=True)
r2 = c4.post("/auth/register/resend", data={"email": "sig@example.com"}).get_data(as_text=True)
ok(r1 == r2, "再送画面は、仮登録の有無にかかわらず同じ表示")
# 8. Google・Apple の土台
with app.app_context():
    with app.test_request_context():
        old = User.query.filter_by(email="old@example.com").first()
        new = User.query.filter_by(email="new@example.com").first()
        ok(identity.plan_external_sign_in("google", "g-1", "old@example.com", True)[0] == identity.NEEDS_LINK, "同じメールの会員がいても自動統合しない（ログインして連携へ）")
        ok(identity.plan_external_sign_in("google", "g-9", "x@example.com", True)[0] == identity.NEW_ACCOUNT, "誰とも一致しなければ新規")
        try:
            identity.link_identity(old, "google", "g-1", "old@example.com", True); ok(False, "本人確認なしで連携できてしまう")
        except identity.IdentityError: ok(True, "本人確認（ログイン直後）でなければ連携できない")
        identity.mark_recent_auth()
        identity.link_identity(old, "google", "g-1", "old@example.com", True)
        res, u = identity.plan_external_sign_in("google", "g-1", "other@example.com", True)
        ok(res == identity.LOGIN and u.id == old.id, "連携後は同じ識別番号で、同じ会員（users.id）としてログイン")
        ok(identity.link_identity(old, "google", "g-1") is not None, "同じ会員への同じ連携は何もしない")
        try:
            identity.link_identity(new, "google", "g-1"); ok(False, "同じ識別番号が2人に")
        except identity.IdentityError: ok(True, "同じ識別番号を別の会員に連携できない")
        try:
            db.session.add(UserIdentity(user_id=new.id, provider="google", subject="g-1")); db.session.commit(); ok(False, "DB制約なし")
        except Exception: db.session.rollback(); ok(True, "DBの一意制約でも止まる")
        identity.link_identity(old, "apple", "a-1", "x@privaterelay.appleid.com", True)
        ok(len(identity.identities_of(old.id)) == 2, "1人の会員にGoogleとAppleを結びつけられる")
        ok(account.purge_user(old.id) and UserIdentity.query.count() == 0, "完全削除のとき連携も消える")
print("ALL DONE")
