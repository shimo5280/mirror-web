"""変更44：お知らせ画面の見た目と動き（announcements.css・announcements.js）"""
import os, sys, sqlite3
from playwright.sync_api import sync_playwright
base = sys.argv[1]            # run_all.py が起動したサーバーのアドレス
APP = os.getcwd()             # run_all.py が作った写し（点検用のデータベース mirror.db がある）
ok_all = True
def ok(c, msg):
    global ok_all
    print(("OK  " if c else "NG  ") + msg, flush=True); ok_all = ok_all and bool(c)

db = os.path.join(APP, "mirror.db")
con = sqlite3.connect(db)
con.execute("insert into announcements(title,body,is_published,published_at,created_at,updated_at) values(?,?,1,datetime('now','-1 hour'),datetime('now'),datetime('now'))",
            ("利用規約が新しくなりました", "12月11日から、利用規約とプライバシーポリシーが新しくなりました。\n次に開いたときに、同意をお願いします。"))
con.execute("insert into announcements(title,body,is_published,published_at,created_at,updated_at) values(?,?,1,datetime('now','-2 hour'),datetime('now'),datetime('now'))",
            ("チュートリアル動画を追加しました", "ルナの案内から見られます。"))
con.commit(); con.close()

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        bad = []; pg.on("response", lambda r: bad.append(r.url) if r.status >= 400 and "/static/" in r.url else None)
        pg.goto(base + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234"); pg.click("button[type=submit]"); pg.wait_for_timeout(500)
        cnt = lambda: pg.request.get(base + "/announcements/unread-count").json()["count"]
        ok(cnt() == 2, "はじめは未読が2件")
        pg.goto(base + "/announcements"); pg.wait_for_timeout(400)
        ok(not bad, "見た目と動きのファイルが読み込める（足りないファイルなし）%s" % bad)
        ok(pg.evaluate("getComputedStyle(document.querySelector('.anCard')).borderRadius") == "20px", "見た目（カードの形）が付いている")
        items = pg.locator(".anItem"); ok(items.count() == 2, "お知らせが2件並ぶ")
        ok(pg.locator(".anNew:visible").count() == 2, "どちらにも NEW が付いている")
        ok(pg.locator(".anBodyText:visible").count() == 0, "はじめは本文は閉じている")
        first = items.nth(0)
        first.locator(".anHead").click(); pg.wait_for_timeout(600)
        ok(first.locator(".anBodyText").is_visible(), "題名を押すと本文が開く")
        ok("次に開いたときに" in first.locator(".anBodyText").inner_text() and "\n" in first.locator(".anBodyText").inner_text(), "本文の改行がそのまま見える")
        ok(first.locator(".anNew").is_hidden(), "開いたお知らせの NEW が消える")
        ok(cnt() == 1, "サーバーにも「読んだ」が伝わり、未読が1件になる")
        first.locator(".anHead").click(); pg.wait_for_timeout(200)
        ok(first.locator(".anBodyText").is_hidden(), "もう一度押すと閉じる")
        first.locator(".anHead").click(); pg.wait_for_timeout(400)
        ok(cnt() == 1, "読んだお知らせを開き直しても、未読の数は変わらない")
        pg.reload(); pg.wait_for_timeout(400)
        ok(pg.locator(".anNew:visible").count() == 1, "開き直しても、読んだお知らせには NEW が付かない")
        ok(not errs, "画面のエラーなし %s" % errs)
        pg.screenshot(path=os.path.join(APP, "t44_announcements.png"), full_page=True)
        b.close()
finally:
    pass
print("t44 " + ("終わり" if ok_all else "不合格あり"))
sys.exit(0 if ok_all else 1)
