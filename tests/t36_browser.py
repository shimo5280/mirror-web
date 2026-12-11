"""変更36：背景透明化（/bg-remove）範囲選択を「タップで選ぶ」方式に戻す
  ・タップした所から続いている似た色の範囲が選ばれる。何か所かタップすると、選択に足していく
  ・ピンクは薄く、選択のふちだけ濃い（服との境目が見える）
  ・はみ出した所は「選択を削る」で外せる。強さを変えて選び直しても、外した所は外れたまま
  ・「選択範囲を透明化」で、選んだ所だけが一括で透明になる（取り消しで戻せる）
  ・消す・戻すブラシ、自動透明化、取り消しは今までどおり
"""
import sys, os, tempfile
from playwright.sync_api import sync_playwright
B = sys.argv[1]
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)

from PIL import Image
# 400×400：灰色の背景を、上から下まで続く赤い帯（x=190〜209）で左右に分けた画像。真ん中に赤い四角（服の代わり）
im = Image.new("RGBA", (400, 400), (230, 230, 230, 255))
for y in range(400):
    for x in range(190, 210):
        im.putpixel((x, y), (200, 60, 90, 255))
for y in range(150, 250):
    for x in range(140, 260):
        im.putpixel((x, y), (200, 60, 90, 255))
img_path = os.path.join(tempfile.gettempdir(), "mirror_bg36_tap.png")
im.save(img_path, "PNG")

TRANSPARENT = """(()=>{const c=document.getElementById('editCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]<128)n++;}return n;})()"""
SELCOUNT = """(()=>{const c=document.getElementById('selCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]>0)n++;}return n;})()"""
def sel_alpha(pg, x, y):
    return pg.evaluate("(([x,y])=>document.getElementById('selCanvas').getContext('2d').getImageData(x,y,1,1).data[3])", [x, y])

def open_editor(pg):
    pg.goto(B + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234")
    pg.click("button.authSubmit"); pg.wait_for_load_state()
    pg.goto(B + "/bg-remove"); pg.wait_for_load_state()
    pg.wait_for_selector("#devicePick", state="attached")
    pg.set_input_files("#devicePick", img_path)
    pg.wait_for_function("document.getElementById('editCanvas') && document.getElementById('editCanvas').width > 0")
    pg.wait_for_timeout(500)

def to_screen(pg, x, y):
    # ボタンを押すと画面が下に動くことがあるので、画像が見える位置に戻してから座標を出す
    pg.evaluate("document.getElementById('canvasWrap').scrollIntoView({block:'nearest'})")
    r = pg.evaluate("(()=>{const r=document.getElementById('editCanvas').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    return r[0] + (x + 0.5) / 400 * r[2], r[1] + (y + 0.5) / 400 * r[3]

def mouse_drag(pg, pts):
    pg.mouse.move(*pts[0]); pg.mouse.down()
    for i in range(1, len(pts)):
        (x0, y0), (x1, y1) = pts[i - 1], pts[i]
        for k in range(1, 9):
            pg.mouse.move(x0 + (x1 - x0) * k / 8, y0 + (y1 - y0) * k / 8)
    pg.mouse.up(); pg.wait_for_timeout(200)

def ops(pg, sel):
    """操作のボタンを押す。スマホの幅では、操作の板（「操作切り替え」で出す）を開いて押し、板が出たままなら閉じる（変更37）。"""
    mobile = pg.evaluate("!!document.getElementById('sheetOpen') && getComputedStyle(document.getElementById('modeBar')).display !== 'none'")
    if mobile:
        pg.click('#sheetOpen'); pg.wait_for_timeout(350)
    pg.click(sel)
    if mobile:
        pg.wait_for_timeout(350)
        if pg.evaluate("document.querySelector('.editor-card').dataset.ui === 'ops'"):
            pg.click('#sheetClose'); pg.wait_for_timeout(350)

def set_range(pg, rid, v):
    pg.evaluate("(([id,v])=>{const r=document.getElementById(id);r.value=String(v);r.dispatchEvent(new Event('input',{bubbles:true}));})", [rid, v])
    pg.wait_for_timeout(300)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    # ---- スマホ（指でタップ） ----
    ctx = br.new_context(viewport={"width": 390, "height": 664}, has_touch=True, is_mobile=True)
    pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    open_editor(pg)
    ops(pg, '[data-action="tool"][data-value="wand"]'); pg.wait_for_timeout(200)
    ok("タップ" in pg.text_content("#selInfo"), "範囲選択を選ぶと「消したい背景をタップ」と案内が出る")
    pg.touchscreen.tap(*to_screen(pg, 50, 50)); pg.wait_for_timeout(400)
    n1 = pg.evaluate(SELCOUNT)
    ok(n1 > 60000 and sel_alpha(pg, 50, 50) > 0 and sel_alpha(pg, 350, 50) == 0 and sel_alpha(pg, 200, 200) == 0,
       "左の背景をタップ：左の背景だけが選ばれる（赤い帯の向こうと、服は選ばれない）（%d画素）" % n1)
    ok(pg.evaluate(TRANSPARENT) == 0, "選んだだけでは、まだ消えない")
    ok(sel_alpha(pg, 50, 50) == 70 and sel_alpha(pg, 189, 50) == 220, "ピンクは薄く（中は 70/255）、ふちだけ濃い（220/255）")
    pg.touchscreen.tap(*to_screen(pg, 350, 350)); pg.wait_for_timeout(400)
    n2 = pg.evaluate(SELCOUNT)
    ok(n2 > n1 + 60000 and sel_alpha(pg, 50, 50) > 0 and sel_alpha(pg, 350, 50) > 0,
       "右の背景もタップ：前の選択に足される（%d → %d画素）" % (n1, n2))
    pg.touchscreen.tap(*to_screen(pg, 60, 60)); pg.wait_for_timeout(400)
    ok(pg.evaluate(SELCOUNT) == n2, "選ばれている所をもう一度タップしても、変わらない")
    ok("選択に足せます" in pg.text_content("#selInfo") and "選択を削る" in pg.text_content("#selInfo"), "選んでいる間の案内（足せる・削れる）")
    # 強さを変えると、その場で選び直す
    set_range(pg, "toleranceRange", 80)
    n_hi = pg.evaluate(SELCOUNT)
    ok(n_hi > n2 and sel_alpha(pg, 200, 200) > 0, "強さを上げると、服（赤）まで広がって選ばれる（%d画素）" % n_hi)
    set_range(pg, "toleranceRange", 32)
    ok(pg.evaluate(SELCOUNT) == n2, "強さを戻すと、元の選択に戻る（タップした2か所とも）")
    # 選択を削る：なぞった所が外れ、強さを変えても外れたまま
    ops(pg, "#selCutBtn"); pg.wait_for_timeout(200)
    mouse_drag(pg, [to_screen(pg, 20, 300), to_screen(pg, 150, 300)])
    n_cut = pg.evaluate(SELCOUNT)
    ok(n_cut < n2 and sel_alpha(pg, 80, 300) == 0 and sel_alpha(pg, 80, 50) > 0, "「選択を削る」でなぞった所が、選択から外れる（%d → %d画素）" % (n2, n_cut))
    set_range(pg, "toleranceRange", 40); set_range(pg, "toleranceRange", 32)
    n_cut = pg.evaluate(SELCOUNT)              # 選び直したあとの、正確な選択の数（削った所を除く）
    ok(sel_alpha(pg, 80, 300) == 0 and sel_alpha(pg, 80, 50) > 0 and n_cut < n2, "強さを変えて選び直しても、削った所は外れたまま（%d画素）" % n_cut)
    ops(pg, "#selCutBtn"); pg.wait_for_timeout(200)       # 削るのをやめて、タップで選ぶのに戻る
    ok("タップ" in pg.text_content("#selInfo"), "もう一度「選択を削る」を押すと、タップで選ぶのに戻る")
    # 一括透明化
    ops(pg, "#wandApplyBtn"); pg.wait_for_timeout(500)
    t1 = pg.evaluate(TRANSPARENT)
    ok(abs(t1 - n_cut) <= 2 and pg.evaluate(SELCOUNT) == 0, "「選択範囲を透明化」で、選んだ所だけが一括で透明になる（%d画素）" % t1)
    px = pg.evaluate("(()=>{const d=document.getElementById('editCanvas').getContext('2d').getImageData(200,200,1,1).data;return d[3]})()")
    ok(px == 255, "服（赤）は消えていない")
    ops(pg, "#undoBtn"); pg.wait_for_timeout(300)
    ok(pg.evaluate(TRANSPARENT) == 0, "「取り消し」で戻せる")
    # 指を動かしたら、タップではない（選ばない）
    ops(pg, '[data-action="tool"][data-value="wand"]')
    mouse_drag(pg, [to_screen(pg, 30, 100), to_screen(pg, 120, 100)])
    ok(pg.evaluate(SELCOUNT) == 0, "範囲選択で指を動かしたときは、選ばない（タップのときだけ選ぶ）")
    # 今までの機能
    ops(pg, '[data-action="tool"][data-value="erase"]')
    mouse_drag(pg, [to_screen(pg, 30, 100), to_screen(pg, 120, 100)])
    e1 = pg.evaluate(TRANSPARENT)
    ok(e1 > 0, "消すブラシは今までどおり（%d画素）" % e1)
    ops(pg, '[data-action="tool"][data-value="restore"]')
    mouse_drag(pg, [to_screen(pg, 30, 100), to_screen(pg, 120, 100)])
    ok(pg.evaluate(TRANSPARENT) < e1, "戻すブラシは今までどおり")
    ops(pg, "#applyBtn"); pg.wait_for_timeout(1500)
    ok(pg.evaluate(TRANSPARENT) > 100000, "自動透明化（背景を透明化する）は今までどおり")
    ok(not errs, "画面のエラーなし %s" % errs[:1])
    ctx.close()

    # ---- パソコン（マウスでクリック） ----
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    open_editor(pg)
    ops(pg, '[data-action="tool"][data-value="wand"]')
    pg.mouse.click(*to_screen(pg, 50, 50)); pg.wait_for_timeout(400)
    ok(pg.evaluate(SELCOUNT) > 60000, "パソコン：クリックでも同じように選べる")
    pg.mouse.move(*to_screen(pg, 100, 100))
    ok(pg.evaluate("getComputedStyle(document.getElementById('brushCursor')).display") == "none", "範囲選択（タップで選ぶ）の間は、丸カーソルを出さない")
    ops(pg, "#selCutBtn"); pg.mouse.move(*to_screen(pg, 100, 120)); pg.mouse.move(*to_screen(pg, 101, 121))
    ok(pg.evaluate("getComputedStyle(document.getElementById('brushCursor')).display") == "block", "「選択を削る」の間は、丸カーソルが出る")
    pg.close(); br.close()
print("結果: %d / %d" % (sum(res), len(res)))
