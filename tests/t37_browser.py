"""変更37：背景透明化（/bg-remove）スマホの「下の段」と「めくって出す操作の板」
  ・下の段は画面の一番下にいつも見えていて、スクロールしなくても届く
  ・「操作切り替え」を上にめくる（または押す）と操作の板が出て、下にめくる（押す）と下がる
  ・板が出ている間は、画像に触っても変わらない。画像（幕）を押す・道具を選ぶと板が下がる
  ・選択があるときは、下の段が「透明化／選択を削る／キャンセル」に入れ替わる
  ・パソコンの幅は今までどおり
"""
import sys, os, tempfile
from playwright.sync_api import sync_playwright
B = sys.argv[1]
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)

from PIL import Image
im = Image.new("RGBA", (400, 400), (230, 230, 230, 255))
for y in range(150, 250):
    for x in range(140, 260):
        im.putpixel((x, y), (200, 60, 90, 255))
img_path = os.path.join(tempfile.gettempdir(), "mirror_bg37_test.png")
im.save(img_path, "PNG")

TRANSPARENT = """(()=>{const c=document.getElementById('editCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]<128)n++;}return n;})()"""
SELCOUNT = """(()=>{const c=document.getElementById('selCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]>0)n++;}return n;})()"""
BOX = "(s)=>{const e=document.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect();return {l:r.left,t:r.top,w:r.width,h:r.height,b:r.bottom}}"
def box(pg, sel): return pg.evaluate("(%s)('%s')" % (BOX, sel))
def ui(pg): return pg.evaluate("document.querySelector('.editor-card').dataset.ui")
def panel_up(pg):
    return pg.evaluate("(()=>{const p=document.getElementById('ctlPanel');const r=p.getBoundingClientRect();"
                       "return getComputedStyle(p).visibility==='visible' && r.top < innerHeight - 60;})()")

def open_editor(pg):
    pg.goto(B + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234")
    pg.click("button.authSubmit"); pg.wait_for_load_state()
    pg.goto(B + "/bg-remove"); pg.wait_for_load_state()
    pg.wait_for_selector("#devicePick", state="attached")
    pg.set_input_files("#devicePick", img_path)
    pg.wait_for_function("document.getElementById('editCanvas') && document.getElementById('editCanvas').width > 0")
    pg.wait_for_timeout(500)

def to_screen(pg, x, y):
    r = pg.evaluate("(()=>{const r=document.getElementById('editCanvas').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    return r[0] + (x + 0.5) / 400 * r[2], r[1] + (y + 0.5) / 400 * r[3]

def drag(pg, x0, y0, x1, y1, steps=12):
    pg.mouse.move(x0, y0); pg.mouse.down()
    for i in range(1, steps + 1):
        pg.mouse.move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
    pg.mouse.up(); pg.wait_for_timeout(450)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for (w, h) in [(390, 664), (375, 560), (430, 932)]:
        tag = "%d×%d" % (w, h)
        ctx = br.new_context(viewport={"width": w, "height": h}, has_touch=True, is_mobile=True)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        open_editor(pg)
        bar, cw = box(pg, "#modeBar"), box(pg, "#canvasWrap")
        ok(bar["b"] <= h + 1 and bar["t"] < h and pg.is_visible("#sheetOpen") and "操作切り替え" in pg.inner_text("#sheetOpen"),
           "%s：下の段が画面の一番下に見えていて、「操作切り替え」がある" % tag)
        ok(cw["b"] <= bar["t"] + 1 and cw["h"] >= 280, "%s：画像は下の段の上までちょうど（高さ%dpx）" % (tag, cw["h"]))
        ok(pg.evaluate("document.documentElement.scrollHeight <= innerHeight + 2"), "%s：スクロールしなくても全部に届く" % tag)
        ok(not panel_up(pg) and pg.evaluate("document.querySelector('[data-action=tool][data-active=true]').dataset.value") == "erase", "%s：最初は板は下がっていて、道具は「消す」" % tag)
        # なぞると消える／下の段の取り消し
        cx, cy = to_screen(pg, 60, 60)
        drag(pg, cx, cy, cx + 50, cy)
        e1 = pg.evaluate(TRANSPARENT)
        pg.click("#undoBtn2"); pg.wait_for_timeout(200)
        ok(e1 > 0 and pg.evaluate(TRANSPARENT) == 0, "%s：なぞると消えて、下の段の「取り消し」ですぐ戻せる" % tag)
        # 押して開く・押して閉じる
        pg.click("#sheetOpen"); pg.wait_for_timeout(400)
        ok(panel_up(pg) and ui(pg) == "ops", "%s：「操作切り替え」を押すと、板が出る" % tag)
        pg.click("#sheetClose"); pg.wait_for_timeout(400)
        ok(not panel_up(pg) and ui(pg) == "draw", "%s：板の「操作切り替え」を押すと、下がる" % tag)
        # めくって開く・めくって閉じる
        hb = box(pg, "#sheetOpen")
        drag(pg, hb["l"] + hb["w"] / 2, hb["t"] + hb["h"] / 2, hb["l"] + hb["w"] / 2, hb["t"] - 200)
        ok(panel_up(pg) and ui(pg) == "ops", "%s：「操作切り替え」を上にめくると、板が出る" % tag)
        hc = box(pg, "#sheetClose")
        drag(pg, hc["l"] + hc["w"] / 2, hc["t"] + hc["h"] / 2, hc["l"] + hc["w"] / 2, hc["t"] + 220)
        ok(not panel_up(pg) and ui(pg) == "draw", "%s：板を下にめくると、下がる" % tag)
        drag(pg, hb["l"] + hb["w"] / 2, hb["t"] + hb["h"] / 2, hb["l"] + hb["w"] / 2, hb["t"] + hb["h"] / 2 - 15, steps=4)
        ok(not panel_up(pg), "%s：少しめくっただけなら、出ない（元に戻る）" % tag)
        # 板が出ている間は、画像に触っても変わらない／幕を押すと下がる
        pg.click("#sheetOpen"); pg.wait_for_timeout(400)
        pt = box(pg, "#ctlPanel")
        vis = (max(cw["t"], 0) + pt["t"]) / 2
        ok(pt["t"] - max(cw["t"], 0) >= 80, "%s：板が出ていても、画像の上の部分は見えている（%dpx）" % (tag, pt["t"] - max(cw["t"], 0)))
        drag(pg, cx, vis, cx + 50, vis)
        ok(pg.evaluate(TRANSPARENT) == 0, "%s：板が出ている間は、画像に触っても消えない" % tag)
        ok(not panel_up(pg), "%s：画像（暗い幕）を押すと、板が下がる" % tag)
        # 板で道具を選ぶと、板が下がる（変更39：下の段の道具の名前は「AIで切り抜く」に入れ替え）
        pg.click("#sheetOpen"); pg.wait_for_timeout(400)
        pg.click('[data-action="tool"][data-value="wand"]'); pg.wait_for_timeout(400)
        ok(not panel_up(pg) and pg.evaluate("document.querySelector('[data-action=tool][data-active=true]').dataset.value") == "wand", "%s：板で「範囲選択」を選ぶと、板が下がり、「範囲選択」になる" % tag)
        # タップで選ぶ → 下の段が入れ替わる
        pg.touchscreen.tap(*to_screen(pg, 30, 30)); pg.wait_for_timeout(400)
        ok(pg.is_visible("#barApplyBtn") and not pg.is_visible("#undoBtn2") and pg.evaluate(SELCOUNT) > 0,
           "%s：選択があるときは、下の段が「透明化／選択を削る／キャンセル」になる" % tag)
        pg.click('#barSel [data-action="wand-cancel"]'); pg.wait_for_timeout(300)
        ok(pg.evaluate(SELCOUNT) == 0 and pg.is_visible("#undoBtn2"), "%s：下の段の「キャンセル」で選択がなくなり、ふだんの段に戻る" % tag)
        pg.touchscreen.tap(*to_screen(pg, 30, 30)); pg.wait_for_timeout(400)
        n_sel = pg.evaluate(SELCOUNT)
        pg.click("#barCutBtn"); pg.wait_for_timeout(200)
        ok(pg.get_attribute("#barCutBtn", "data-active") == "true", "%s：下の段の「選択を削る」で、削るに切り替わる" % tag)
        sx, sy = to_screen(pg, 20, 350)
        drag(pg, sx, sy, sx + 80, sy)
        ok(pg.evaluate(SELCOUNT) < n_sel, "%s：なぞると、選択から外れる" % tag)
        pg.click("#barCutBtn"); pg.wait_for_timeout(200)
        pg.click("#barApplyBtn"); pg.wait_for_timeout(500)
        t1 = pg.evaluate(TRANSPARENT)
        ok(t1 > 100000 and pg.evaluate(SELCOUNT) == 0 and pg.is_visible("#undoBtn2"),
           "%s：下の段の「透明化」で、選んだ所が一括で透明になる（%d画素）" % (tag, t1))
        pg.click("#undoBtn2"); pg.wait_for_timeout(300)
        ok(pg.evaluate(TRANSPARENT) == 0, "%s：「取り消し」で戻せる" % tag)
        # 板の中のボタンは、全部届く
        pg.click("#sheetOpen"); pg.wait_for_timeout(400)
        reach = True
        for sel in ["#applyBtn", "#saveBtn", "#brushRange", "#toleranceRange", '[data-action="choose-another"]', '[data-action="zoom-in"]']:
            pg.locator(sel).scroll_into_view_if_needed(); pg.wait_for_timeout(50)
            b = box(pg, sel)
            reach &= bool(b and b["t"] >= 0 and b["b"] <= h + 1)
        ok(reach, "%s：板の中の「背景を透明化する」「保存」「ブラシの大きさ」などに、全部届く" % tag)
        pg.click("#applyBtn"); pg.wait_for_timeout(1500)
        ok(pg.evaluate(TRANSPARENT) > 100000, "%s：板の中の「背景を透明化する」（自動透明化）は今までどおり" % tag)
        ok(not errs, "%s：画面のエラーなし %s" % (tag, errs[:1]))
        ctx.close()

    # パソコンの幅：今までどおり
    pg = br.new_page(viewport={"width": 1280, "height": 900}); open_editor(pg)
    ok(pg.evaluate("getComputedStyle(document.getElementById('modeBar')).display") == "none", "パソコンの幅：下の段は出ない")
    ok(pg.is_visible('[data-action="tool"][data-value="erase"]') and pg.is_visible("#applyBtn") and
       pg.evaluate("getComputedStyle(document.getElementById('ctlPanel')).position") == "static" and
       pg.evaluate("getComputedStyle(document.querySelector('.ctl-head')).display") == "none",
       "パソコンの幅：ボタンは今までどおり画像の下に並ぶ")
    cw = box(pg, "#canvasWrap")
    ok(abs(cw["w"] / cw["h"] - 10 / 11) < 0.02, "パソコンの幅：画像の大きさは今までどおり")
    pg.close(); br.close()
print("結果: %d / %d" % (sum(res), len(res)))
