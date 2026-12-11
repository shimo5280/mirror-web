"""変更35：スマホのクローゼット（/smartphone-closet）のチュートリアル（使い方）"""
import sys
from playwright.sync_api import sync_playwright
B = sys.argv[1]
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)
TEXTS = [
    "春・夏・秋・冬・コスプレの5つのジャンルに分けて、服の収納場所を切り替えられるよ♪",
    "各ハンガーに1着ずつ服を収納できるよ♪ ハンガーを押すと、収納されている服が中央に表示されるよ。",
    "スマホに保存してある画像の中から、収納したい服の画像を選んでね♪ 選んだ画像はクローゼットの中央に表示されるよ。",
    "中央に表示されている服を、選択したハンガーに保存するよ♪",
    "収納した服は、私がルナの案内所で預かっておくね♪ 合成するときに使えるよ。",
]
SPY = """(()=>{window.__fileClicks=0;const o=HTMLInputElement.prototype.click;HTMLInputElement.prototype.click=function(){if(this.type==='file'){window.__fileClicks++;return;}return o.apply(this,arguments)};
window.__saves=0;const S=window.MirrorStorageV2;if(S){const r=S.registerOutfit;S.registerOutfit=function(){window.__saves++;return r.apply(this,arguments)};
const c=S.closet.setSlot;S.closet.setSlot=function(){window.__saves++;return c.apply(this,arguments)};}})()"""
BOX = "(s)=>{const r=document.querySelector(s).getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]}"

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for (w, h) in [(390, 664), (360, 640), (430, 932)]:
        pg = br.new_page(viewport={"width": w, "height": h})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(B + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234")
        pg.click("button.authSubmit"); pg.wait_for_load_state()
        pg.goto(B + "/smartphone-closet"); pg.wait_for_load_state(); pg.wait_for_timeout(500)
        tag = "%d×%d" % (w, h)
        pg.evaluate(SPY)
        if w == 390:
            ok(pg.inner_text("#phone-selectFileBtn") == "服を選択", "「画像選択」の表示名が「服を選択」になっている")
            pg.click("#phone-selectFileBtn")
            ok(pg.evaluate("window.__fileClicks") == 1, "「服を選択」を押すと、今までどおり画像を選ぶ画面が開く（機能は同じ）")
            pg.evaluate("window.__fileClicks=0")
            pg.click("#phone-autumnBtn"); pg.wait_for_timeout(200)
        ok(pg.is_visible("#phone-tutorialBtn") and pg.inner_text("#phone-tutorialBtn") == "使い方", "%s：「使い方」ボタンがある" % tag)
        pg.click("#phone-tutorialBtn"); pg.wait_for_timeout(300)
        ok(pg.is_visible(".ct-overlay"), "%s：押すとチュートリアルが開く" % tag)
        imgs = pg.evaluate("[...document.querySelectorAll('.ct-overlay img')].map(i=>[i.getAttribute('src'),i.complete&&i.naturalWidth>0])")
        ok(all(x[1] for x in imgs) and any("calot.png" in x[0] for x in imgs) and any("closet-open.png" in x[0] for x in imgs),
           "%s：既存のクローゼットとルナの画像が出ている（%d枚）" % (tag, len(imgs)))
        ok(pg.evaluate("[...document.querySelectorAll('.ct-frame')].length") == 5 and
           pg.evaluate("[...document.querySelectorAll('.ct-badge')].map(b=>b.textContent).join('')") == "12345", "%s：①〜⑤の枠と番号" % tag)
        fits = pg.evaluate("""(()=>{const o=document.querySelector('.ct-overlay');const all=[...o.querySelectorAll('.ct-step,.ct-figure,.ct-luna,.ct-bubble,.ct-close')];
          return o.scrollHeight<=o.clientHeight+1 && all.every(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1&&r.left>=0&&r.right<=innerWidth+1})})()""")
        ok(fits, "%s：スクロールせずに全部が画面に収まる" % tag)
        steps_h = pg.evaluate("Math.min(...[...document.querySelectorAll('.ct-step')].map(b=>b.getBoundingClientRect().height))")
        ok(steps_h >= 44, "%s：説明ボタンは指で押しやすい高さ（%dpx）" % (tag, steps_h))
        fig0, luna0 = pg.evaluate("(%s)('.ct-figure')" % BOX), pg.evaluate("(%s)('.ct-luna')" % BOX)
        good = True
        for i in range(5):
            pg.click(".ct-step >> nth=%d" % i); pg.wait_for_timeout(80)
            t = pg.inner_text(".ct-bubble").replace("\n", "")
            good &= t == "①②③④⑤"[i] + TEXTS[i]
            good &= pg.evaluate("[...document.querySelectorAll('.ct-step')].map(b=>b.getAttribute('aria-pressed')).join(',')") == ",".join("true" if k == i else "false" for k in range(5))
        ok(good, "%s：①〜⑤を押すと、吹き出しが指定どおりの文章に変わる" % tag)
        ok(pg.evaluate("(%s)('.ct-figure')" % BOX) == fig0 and pg.evaluate("(%s)('.ct-luna')" % BOX) == luna0,
           "%s：説明を切り替えても、クローゼットとルナの絵は動かない" % tag)
        # チュートリアルの中の「服を選択」「SAVE」「GO」や季節・ハンガーの絵を押しても、何も起きない
        url0 = pg.url
        for sel in [".ct-pill-select", ".ct-pill-save", ".ct-pill-go", ".ct-season >> nth=2", ".ct-hanger >> nth=0"]:
            bx = pg.evaluate("(%s)('%s')" % (BOX, sel.split(" >>")[0]))
            pg.mouse.click(bx[0] + bx[2] / 2, bx[1] + bx[3] / 2)
        pg.wait_for_timeout(300)
        ok(pg.evaluate("window.__fileClicks") == 0 and pg.evaluate("window.__saves") == 0 and pg.url == url0,
           "%s：チュートリアルの中では、画像選択・保存・移動は起きない" % tag)
        if w == 390:
            pg.click(".ct-close"); pg.wait_for_timeout(200)
            ok(not pg.is_visible(".ct-overlay"), "×で閉じると、元のクローゼット画面に戻る")
            ok(pg.evaluate("document.getElementById('phone-autumnBtn').classList.contains('active')"), "閉じた後も、選んでいた季節（秋）はそのまま")
            pg.click("#phone-tutorialBtn"); pg.wait_for_timeout(200)
            ok(pg.inner_text(".ct-bubble").startswith("クローゼットの使い方を説明するよ"), "開き直すと、最初のあいさつから始まる")
            pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
            ok(not pg.is_visible(".ct-overlay"), "Escキーでも閉じられる")
            pg.click("#phone-selectFileBtn")
            ok(pg.evaluate("window.__fileClicks") == 1, "閉じた後、クローゼットのボタンは今までどおり使える")
        ok(not errs, "%s：画面のエラーなし %s" % (tag, errs[:1]))
        pg.close()
    br.close()
print("結果: %d / %d" % (sum(res), len(res)))
