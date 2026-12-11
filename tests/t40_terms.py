"""変更40：利用規約・プライバシーポリシー 第2.0版と、ログインしたままの会員への再同意"""
import sys, os
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import app as appmod
app = appmod.app
app.config["WTF_CSRF_ENABLED"] = False
app.config["TESTING"] = True
import auth
from extensions import db
from models import User
ok = lambda c, msg: print(("OK  " if c else "NG  ") + msg) or (c or sys.exit(1))
NAV = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html,application/xhtml+xml"}
FETCH = {"Sec-Fetch-Mode": "cors", "Accept": "*/*"}
OLD = {"Accept": "text/html,application/xhtml+xml"}   # Sec-Fetch-Mode を送らない古いブラウザ

ok(auth.CURRENT_TERMS_VERSION == "2.0", "規約の版は 2.0")
c = app.test_client()
# 規約・ポリシーの画面（ログインなしでも見られる）
r = c.get("/auth/terms"); t = r.get_data(as_text=True)
ok(r.status_code == 200 and "第 2.0 版" in t and "SHIMO" in t and "mirrorweb.info@gmail.com" in t, "利用規約の画面：第2.0版・運営者SHIMO・問い合わせ先")
ok("端末の中で処理" in t and "外部のAIサービスに送信することはありません" in t, "利用規約：AI切り抜きは端末内・外部AIへ送らない")
ok("2027年3月末までを一般公開テスト期間" in t and "運営者がご案内した方" not in t, "利用規約：2027年3月末までの一般公開テスト期間（友人限定の記載は残っていない）")
r = c.get("/auth/privacy"); p = r.get_data(as_text=True)
ok(r.status_code == 200 and "SHIMO" in p and "mirrorweb.info@gmail.com" in p and "開示のご請求" in p, "プライバシーポリシー：運営者・問い合わせ先・氏名住所は開示請求に対応")
ok("対応と管理に必要な期間保管し、不要になった情報は適切に削除" in p and "1年" not in p, "プライバシーポリシー：問い合わせの保存期間（一律1年にしない）")
ok("jsDelivr" in p and "Hugging Face" in p, "プライバシーポリシー：AIの部品の読み込み先")

# 第2.0版に同意済みの会員で、ログインしたまま、規約の版が「古い」状態を作る
with app.app_context():
    u = User.query.filter_by(email="a@example.com").first()
    ok(u is not None and u.terms_agreed_version == "2.0", "点検用の会員（今の版に同意済み）")
r = c.post("/auth/login", data={"email": "a@example.com", "password": "apass1234"})
ok(r.status_code == 302 and "/auth/onboarding" not in r.location, "今の版に同意済みなら、ログインしてそのまま進む")
ok(c.get("/smartphone", headers=NAV).status_code == 200, "同意済み：画面を開ける")
with app.app_context():
    u = User.query.filter_by(email="a@example.com").first(); u.terms_agreed_version = "1.0"; db.session.commit()

# ログインしたまま、次に画面を開くと同意画面へ
r = c.get("/smartphone", headers=NAV)
ok(r.status_code == 302 and r.location.endswith("/auth/onboarding"), "ログインしたままでも、次に画面を開くと同意画面へ")
r = c.get("/smartphone", headers=OLD)
ok(r.status_code == 302 and r.location.endswith("/auth/onboarding"), "古いブラウザ（Sec-Fetch-Mode なし）でも同意画面へ")
r = c.get("/smartphone", headers=FETCH)
ok(r.status_code != 302, "画面の中から裏で呼ぶ通信は止めない（開いている画面が途中で壊れないように）")
r = c.get("/auth/onboarding", headers=NAV); o = r.get_data(as_text=True)
ok(r.status_code == 200 and "第 2.0 版" in o and "SHIMO" in o and "同意して進む" in o, "同意画面：新しい本文（第2.0版）と同意ボタン")
for path in ["/auth/terms", "/auth/privacy", "/static/auth/auth.css"]:
    ok(c.get(path, headers=NAV).status_code == 200, "同意前でも開ける：" + path)
# 同意する
r = c.post("/auth/onboarding", data={"agree_terms": "on", "agree_privacy": "on", "terms_version": "2.0"})
ok(r.status_code == 302 and r.location.endswith("/smartphone"), "同意すると、いつもの画面へ")
with app.app_context():
    u = User.query.filter_by(email="a@example.com").first()
    ok(u.terms_agreed_version == "2.0" and u.terms_agreed_at is not None, "同意した版（2.0）と日時が記録される（データベースの作りはそのまま）")
ok(c.get("/smartphone", headers=NAV).status_code == 200, "同意後は、画面を普通に開ける")
# 古い版のまま送られた同意は受け付けない
with app.app_context():
    u = User.query.filter_by(email="a@example.com").first(); u.terms_agreed_version = "1.0"; db.session.commit()
r = c.post("/auth/onboarding", data={"agree_terms": "on", "agree_privacy": "on", "terms_version": "1.0"})
with app.app_context():
    ok(User.query.filter_by(email="a@example.com").first().terms_agreed_version == "1.0", "古い版（1.0）の同意では、同意したことにならない")
# ログアウトはできる
r = c.post("/auth/logout")
ok(r.status_code == 302, "同意前でもログアウトできる")
ok(c.get("/smartphone", headers=NAV).status_code == 200, "ログアウト後は、今までどおり疑似スマホ（ログインなしで開ける画面）が開く")
ok(c.get("/smartphone-closet", headers=NAV).status_code == 302 and "/auth/login" in c.get("/smartphone-closet", headers=NAV).location, "ログインが必要な画面は、今までどおりログイン画面へ")
print("t40 終わり")
