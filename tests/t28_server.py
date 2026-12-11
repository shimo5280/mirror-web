import sys, os
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import app as appmod; app = appmod.app; app.config["WTF_CSRF_ENABLED"] = False
from common import storage_owner
res=[]
def ok(c,m): res.append(bool(c)); print(("OK  " if c else "NG  ")+m)
with app.app_context():
    s = storage_owner.scope_id()
    import sqlite3; dbscope = sqlite3.connect("mirror.db").execute("select scope_id from storage_scopes").fetchone()[0]
    ok(s == dbscope and len(s) == 32, "保存領域IDはデータベースの1行から読む")
    k1, k2 = storage_owner.owner_key(1), storage_owner.owner_key(2)
    ok(k1 == "m:%s:user:1" % s and k1 != k2, "持ち主の印＝保存領域ID＋会員ID（会員ごとに違う）")
    with app.test_request_context():
        t1, t2 = storage_owner.work_tag(1), storage_owner.work_tag(2)
    ok(t1 != t2 and "1" != t1 and "user" not in t1 and len(t1) == 24, "切り替えの目印は会員ごとに違い、会員IDは読み取れない")
c = app.test_client()
r = c.get("/api/storage-owner"); ok(r.status_code == 401, "ログインしていなければ持ち主の印は出ない（401）")
r = c.post("/auth/login", data={"email": "a@example.com", "password": "apass1234"})
ck = c.get_cookie("mirror_wtag"); ok(ck is not None and ck.value == t1, "ログインすると目印のクッキーが付く")
ok(ck is not None and not ck.http_only, "目印は画面のJSから読める（HttpOnlyではない）")
ok(c.get("/api/storage-owner").get_json()["ownerKey"] == k1, "/api/storage-owner は新しい印を返す")
c.post("/auth/logout")
ok(c.get_cookie("mirror_wtag") is None, "ログアウトすると目印は消える")
c.post("/auth/login", data={"email": "b@example.com", "password": "bpass1234"})
ok(c.get_cookie("mirror_wtag").value == t2, "別の会員でログインすると目印が変わる")
ok(c.get("/api/storage-owner").get_json()["ownerKey"] == k2, "持ち主の印も会員2に変わる")
# 第1段階のAPI（合言葉）には影響しない
r = app.test_client().post("/api/v1/auth/login", json={"email": "a@example.com", "password": "apass1234"})
ok(r.status_code == 200 and r.get_json()["member"]["member_id"] == 1, "第1段階のアプリ用ログインは今までどおり")
print("結果: %d / %d" % (sum(res), len(res)))
