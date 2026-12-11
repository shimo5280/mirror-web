import sys, time, json
from playwright.sync_api import sync_playwright
B = sys.argv[1]  # http://127.0.0.1:port
res = []; errs = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="

def login(pg, email, pw):
    pg.goto(B + "/auth/login"); pg.fill("input[name=email]", email); pg.fill("input[name=password]", pw)
    pg.click("button.authSubmit"); pg.wait_for_load_state()
def logout(pg):
    pg.goto(B + "/smartphone"); pg.wait_for_load_state()
    pg.evaluate("document.getElementById('authLogoutForm').requestSubmit()"); pg.wait_for_url(lambda u: "/smartphone" not in u or True); time.sleep(1.5); pg.wait_for_load_state()
def storage(pg):
    pg.goto(B + "/mobile-storage-place"); pg.wait_for_load_state(); pg.wait_for_function("!!window.MirrorStorageV2")
def ev(pg, js): return pg.evaluate("(async () => {" + js + "})()")
def raw_assets(pg):
    return ev(pg, """return await new Promise(r=>{const o=indexedDB.open('MirrorStorageV2');o.onsuccess=()=>{const d=o.result;const q=d.transaction('assets').objectStore('assets').getAll();q.onsuccess=()=>{d.close();r(q.result.map(a=>[a.id,a.type,a.ownerKey]))}}})""")
def counts(pg):
    return ev(pg, "const V=window.MirrorStorageV2;const o={};for(const t of V.TYPES){o[t]=(await V.list({type:t})).length};return o")

with sync_playwright() as p:
    br = p.chromium.launch(); ctx = br.new_context(viewport={"width": 390, "height": 739})
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append((pg.url, str(e))))
    # 以前の形（保存領域IDなし）の画像を、会員1の番号で先に入れておく（既存の画像のつもり）
    login(pg, "a@example.com", "apass1234"); storage(pg)
    ev(pg, """await new Promise(r=>{const o=indexedDB.open('MirrorStorageV2');o.onsuccess=()=>{const d=o.result;const t=d.transaction('assets','readwrite');t.objectStore('assets').put({id:'old_1',type:'outfit',dataUrl:'%s',ownerKey:'user:1',createdAt:'2026-12-01T00:00:00Z'});t.oncomplete=()=>{d.close();r()}}})""" % PNG)
    print("【会員A：4種類を保存】")
    ev(pg, "const V=window.MirrorStorageV2;window._p=await V.registerPerson('%s');await V.registerOutfit('%s');const c=await V.registerComposite('%s');await V.addCompositeToAlbum(c.id);await V.closet.setSlot('spring',0,(await V.list({type:'outfit'}))[0].id)" % (PNG, PNG, PNG))
    ca = counts(pg); ok(ca == {"person": 1, "outfit": 1, "composite": 1, "album": 1}, "Aは人物・服・合成済み・アルバムを各1枚 %s" % ca)
    keyA = ev(pg, "return (await (await fetch('/api/storage-owner')).json()).ownerKey"); ok(keyA.startswith("m:") and keyA.endswith(":user:1"), "Aの持ち主の印 %s" % keyA[:12] + "…")
    raw = raw_assets(pg); ok(any(a[0] == "old_1" for a in raw) and not any(a[0] == "old_1" for a in ev(pg, "return (await window.MirrorStorageV2.list()).map(a=>[a.id])")), "以前の形（user:1）の画像は、Aの一覧に出ない（でも消えていない）")
    idsA = [a[0] for a in raw if a[2] == keyA]; aPerson = [a[0] for a in raw if a[2] == keyA and a[1] == "person"][0]
    print("【ログアウト】")
    logout(pg)
    pg.goto(B + "/mobile-storage-place"); pg.wait_for_load_state(); ok("/auth/login" in pg.evaluate("location.href"), "ログアウト後はストレージの画面に入れない（ログイン画面へ）")
    ok(ev(pg, "return (await fetch('/api/storage-owner')).status") == 401, "ログアウト後は持ち主の印がもらえない（401）")
    ok(ev(pg, "return document.cookie.includes('mirror_wtag')") is False, "ログアウトで目印のクッキーが消えた")
    raw = raw_assets(pg); ok(all(i in [a[0] for a in raw] for i in idsA), "ログアウトしても、Aの画像は消えていない（%d枚）" % len(idsA))
    print("【会員Bでログイン（同じ端末）】")
    login(pg, "b@example.com", "bpass1234"); storage(pg)
    ok(counts(pg) == {"person": 0, "outfit": 0, "composite": 0, "album": 0}, "BにはAの画像が1枚も見えない")
    ok(ev(pg, "return await window.MirrorStorageV2.get('%s')" % aPerson) is None, "AのIDを指定しても、Bは取得できない")
    ok(ev(pg, "return await window.MirrorStorageV2.remove('%s')" % aPerson) is False, "AのIDを指定しても、Bは削除できない")
    ok(ev(pg, "return (await window.MirrorStorageV2.closet.get()).spring.filter(Boolean).length") == 0, "BのクローゼットにAの服は入っていない")
    ev(pg, "await window.MirrorStorageV2.registerOutfit('%s')" % PNG)
    ok(counts(pg)["outfit"] == 1, "Bは自分の服を保存できる")
    print("【枚数の上限は会員ごと】")
    n = ev(pg, "const V=window.MirrorStorageV2;let n=0;for(let i=0;i<12;i++){try{await V.registerPerson('%s');n++}catch(e){if(e.code!=='LIMIT_REACHED')throw e}};return n" % PNG)
    ok(n == 10, "Bの人物は10枚まで（上限は今までどおり）")
    print("【Aで再ログイン】")
    logout(pg); login(pg, "a@example.com", "apass1234"); storage(pg)
    ok(counts(pg) == ca, "Aで再ログインすると、Aの画像がそのまま使える %s" % counts(pg))
    ok(ev(pg, "return (await window.MirrorStorageV2.closet.get()).spring.filter(Boolean).length") == 1, "Aのクローゼットも元のまま")
    ok(ev(pg, "return (await window.MirrorStorageV2.list({type:'person'})).length") == 1 and ev(pg, "const V=window.MirrorStorageV2;try{await V.registerPerson('%s');return 'ok'}catch(e){return e.code}" % PNG) == "ok", "Aの人物はBの10枚に関係なく保存できる")
    ca = counts(pg)  # Aの今の枚数（人物が1枚増えた）
    print("【会員の切り替えで作業途中のデータを消す】")
    pg.goto(B + "/synthesis"); pg.wait_for_load_state()
    ev(pg, """sessionStorage.setItem('synthesisProgress','{"step":2}');sessionStorage.setItem('cameraWork','x');sessionStorage.setItem('synthesisLastActive:normal',String(Date.now()));
      await new Promise(r=>{const o=indexedDB.open('MirrorSynthesisTemp',1);o.onupgradeneeded=()=>{o.result.createObjectStore('images')};o.onsuccess=()=>{const d=o.result;const t=d.transaction('images','readwrite');t.objectStore('images').put('%s','normal:person');t.oncomplete=()=>{d.close();r()}}})""" % PNG)
    # Aのログインが切れた（セッションのクッキーが消えた）ことにして、同じタブでBがログイン
    ctx.clear_cookies(name="session")
    login(pg, "b@example.com", "bpass1234")
    pg.goto(B + "/synthesis"); pg.wait_for_load_state(); time.sleep(0.8)
    ss = ev(pg, "return [sessionStorage.getItem('synthesisProgress'),sessionStorage.getItem('cameraWork'),sessionStorage.getItem('synthesisLastActive:normal')]")
    ok(ss[0] is None and ss[1] is None, "Bに切り替わったら、Aの合成・カメラの途中データは消えている %s" % ss)
    tmp = ev(pg, "return await new Promise(r=>{const o=indexedDB.open('MirrorSynthesisTemp');o.onsuccess=()=>{const d=o.result;if(!d.objectStoreNames.contains('images')){d.close();return r(0)};const q=d.transaction('images').objectStore('images').count();q.onsuccess=()=>{d.close();r(q.result)}}})")
    ok(tmp == 0, "Aの一時画像（MirrorSynthesisTemp）も消えている")
    print("【同じ会員なら作業途中のデータは残る（30分ルールはそのまま）】")
    ev(pg, "sessionStorage.setItem('cameraWork','keep-me')")
    pg.goto(B + "/mobile-storage-place"); pg.wait_for_load_state(); pg.goto(B + "/synthesis"); pg.wait_for_load_state(); time.sleep(0.5)
    ok(ev(pg, "return sessionStorage.getItem('cameraWork')") == "keep-me", "同じ会員Bのまま画面を移っても、途中データは消えない")
    print("【別のタブでログアウト・切り替え】")
    storage(pg); before = counts(pg)
    pg2 = ctx.new_page(); logout(pg2); login(pg2, "a@example.com", "apass1234")
    pg.bring_to_front(); pg.evaluate("document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'))"); time.sleep(1.5); pg.wait_for_load_state()
    after = counts(pg)
    ok(before["person"] == 10 and after == ca, "前のタブに戻ると読み込み直し、Bの画像ではなく今の会員Aの画像になる %s → %s" % (before["person"], after))
    logout(pg2); pg.bring_to_front(); pg.evaluate("window.dispatchEvent(new Event('focus'))"); time.sleep(1.5); pg.wait_for_load_state()
    ok("/auth/login" in pg.evaluate("location.href") and pg.title().startswith("ログイン"), "別のタブでログアウトすると、前のタブもログイン画面へ（画像は出さない）")
    print("【各画面の読み込み（JSのエラーが出ないか）】")
    login(pg, "a@example.com", "apass1234"); errs.clear()
    for u in ["/smartphone", "/auth/onboarding", "/mirror", "/mobile-mirror", "/synthesis", "/simple-synthesis", "/smartphone-closet", "/storage-place", "/mobile-storage-place", "/camera", "/bg-remove", "/shop", "/handoff"]:
        r = pg.goto(B + u); pg.wait_for_load_state(); time.sleep(0.6)
        ok(r.status == 200 and "/auth/login" not in pg.url, "%s が開く" % u)
    ok(not errs, "画面のJSエラーなし %s" % errs[:3])
    storage(pg); ok(counts(pg) == ca, "画面を回ったあともAの画像はそのまま")
    print("【退会の完了画面の「この端末の画像を削除」】")
    pg.goto(B + "/auth/withdraw"); pg.wait_for_load_state()
    pg.fill("input[name=password]", "apass1234")
    for sel in ["input[type=checkbox]"]:
        for cb in pg.query_selector_all(sel): cb.check()
    pg.click("button[type=submit]"); pg.wait_for_load_state()
    pg.on("dialog", lambda d: d.accept()); pg.click("#cleanupBtn"); time.sleep(1)
    raw = raw_assets(pg)
    ok(not any(a[2] == keyA for a in raw), "退会した会員Aの画像だけが消えた")
    ok(any(a[2].endswith(":user:2") for a in raw) and any(a[0] == "old_1" for a in raw), "Bの画像と、以前の形の画像は残っている")
    br.close()
print("結果: %d / %d" % (sum(res), len(res)))
