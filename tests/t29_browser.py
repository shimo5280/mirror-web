import sys, time
from playwright.sync_api import sync_playwright
B=sys.argv[1]; res=[]; errs=[]
PNG="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
def ok(c,m): res.append(bool(c)); print(("OK  " if c else "NG  ")+m, flush=True)
def ev(pg,js): return pg.evaluate("(async()=>{"+js+"})()")
def login(pg,e,p):
    pg.goto(B+"/auth/login"); pg.fill("input[name=email]",e); pg.fill("input[name=password]",p); pg.click("button.authSubmit"); pg.wait_for_load_state()
def logout(pg):
    pg.goto(B+"/smartphone"); pg.wait_for_load_state()
    # 疑似スマホのログインアイコンを押したときと同じ処理（smartphone.js の launchApp → form.submit()）
    pg.once("dialog", lambda d: d.accept())
    pg.evaluate("launchApp({id:'loginArea',mode:'logout'})"); time.sleep(2.5); pg.wait_for_load_state()
def counts(pg):
    pg.goto(B+"/mobile-storage-place"); pg.wait_for_load_state(); pg.wait_for_function("!!window.MirrorStorageV2")
    return ev(pg,"const V=window.MirrorStorageV2;const o={};for(const t of V.TYPES){o[t]=(await V.list({type:t})).length};return o")
KEYS=["cameraWork","bgRemoveWork","synthesisProgress","synthesisLastActive:camera","synthesisLastActive:bgRemove"]
def work(pg):
    return ev(pg,"return %s.map(k=>sessionStorage.getItem(k))"%KEYS)
def temp(pg):
    return ev(pg,"""return await new Promise(r=>{const o=indexedDB.open('MirrorSynthesisTemp');o.onsuccess=()=>{const d=o.result;if(!d.objectStoreNames.contains('images')){d.close();return r([])};const q=d.transaction('images').objectStore('images').getAllKeys();q.onsuccess=()=>{d.close();r(q.result)}};o.onerror=()=>r([])})""")
def make_work(pg):
    # カメラ画面の作業途中の仕組み（SynthesisWorkState）を使って、カメラ・透明化の途中データを作る
    pg.goto(B+"/camera"); pg.wait_for_load_state(); pg.wait_for_function("!!window.SynthesisWorkState")
    ev(pg,"""const W=window.SynthesisWorkState;
      const cam=W.create({name:'camera',keys:['cameraWork']}); cam.touch(); sessionStorage.setItem('cameraWork','{"step":"shot"}'); cam.touch(); await cam.saveImage('shot','%s');
      const bg=W.create({name:'bgRemove',keys:['bgRemoveWork']}); bg.touch(); sessionStorage.setItem('bgRemoveWork','{"step":"edit"}'); bg.touch(); await bg.saveImage('src','%s');
      sessionStorage.setItem('synthesisProgress','{"step":2}');"""%(PNG,PNG))

with sync_playwright() as p:
    br=p.chromium.launch(); ctx=br.new_context(viewport={"width":390,"height":739}); pg=ctx.new_page()
    pg.on("pageerror",lambda e: errs.append(str(e)))
    print("【準備：会員Aが4種類を正式に保存】")
    login(pg,"a@example.com","apass1234")
    counts(pg); ev(pg,"const V=window.MirrorStorageV2;await V.registerPerson('%s');await V.registerOutfit('%s');const c=await V.registerComposite('%s');await V.addCompositeToAlbum(c.id)"%(PNG,PNG,PNG))
    ca=counts(pg); ok(ca=={"person":1,"outfit":1,"composite":1,"album":1},"Aの保存済み画像 %s"%ca)
    print("【ログアウトで作業途中データを削除】")
    make_work(pg); w=work(pg); t=temp(pg); print("    ログアウト前の途中データ:", w)
    ok(all(w) and len(t)==2,"ログアウト前：カメラ・透明化の途中データと一時画像がある（一時画像 %s）"%t)
    logout(pg)
    print("    ログアウト後に残ったもの:", pg.evaluate("Object.keys(sessionStorage)"))
    ok(all(v is None for v in work(pg)),"ログアウト後：カメラ・透明化・合成の途中データが消えた %s"%work(pg))
    ok(temp(pg)==[],"ログアウト後：一時画像（MirrorSynthesisTemp）も消えた")
    print("【同じ会員で再ログイン】")
    login(pg,"a@example.com","apass1234")
    pg.goto(B+"/camera"); pg.wait_for_load_state(); time.sleep(0.8)
    ok(pg.evaluate("sessionStorage.getItem('cameraWork')") is None and temp(pg)==[],"再ログインしても、カメラの途中データは戻らない")
    pg.goto(B+"/bg-remove"); pg.wait_for_load_state(); time.sleep(0.8)
    ok(pg.evaluate("sessionStorage.getItem('bgRemoveWork')") is None and temp(pg)==[],"再ログインしても、透明化の途中データは戻らない")
    ok(counts(pg)==ca,"正式に保存した画像（人物・服・合成済み・アルバム）はそのまま %s"%counts(pg))
    print("【別の会員】")
    make_work(pg); logout(pg); login(pg,"b@example.com","bpass1234")
    ok(counts(pg)=={"person":0,"outfit":0,"composite":0,"album":0},"会員BにはAの画像が見えない")
    pg.goto(B+"/camera"); pg.wait_for_load_state(); time.sleep(0.5)
    ok(all(v is None for v in work(pg)[:3]) and temp(pg)==[],"会員BにAの作業途中データは出ない")
    print("【30分ルール（ログアウトしない場合）】")
    make_work(pg); pg.goto(B+"/mobile-storage-place"); pg.wait_for_load_state(); pg.goto(B+"/camera"); pg.wait_for_load_state(); time.sleep(0.8)
    ok(pg.evaluate("sessionStorage.getItem('cameraWork')") is not None,"30分以内なら、画面を移っても途中データは残る（今までどおり）")
    # 画面を開いたまま30分たった（最後の操作の時刻を31分前にして、画面に戻ったときの確認を起こす）
    pg.evaluate("sessionStorage.setItem('synthesisLastActive:camera',String(Date.now()-31*60*1000));window.dispatchEvent(new Event('focus'))")
    time.sleep(2); pg.wait_for_load_state()
    ok(pg.evaluate("sessionStorage.getItem('cameraWork')") is None and not [k for k in temp(pg) if k.startswith("camera:")],"画面を開いたまま30分たつと、カメラの途中データと一時画像は消える（今までどおり）")
    ok(not errs,"画面のJSエラーなし %s"%errs[:2])
    logout(pg); login(pg,"a@example.com","apass1234")
    ok(counts(pg)==ca,"最後にもう一度Aでログイン：Aの画像はそのまま")
    br.close()
print("結果: %d / %d"%(sum(res),len(res)))
