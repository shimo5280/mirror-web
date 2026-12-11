"""変更34：背景透明化（/bg-remove）
  ・スマホの幅では画像の表示が大きくなる（パソコンの幅は今までどおり）
  ・拡大しても、ブラシの丸は画面の上で同じ大きさ（拡大するほど、画像の上では細かく塗れる）
"""
import sys, os, io, tempfile, base64
from playwright.sync_api import sync_playwright
B = sys.argv[1]
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)

# 400×400 の、真ん中だけ色の違う画像（背景透明化の練習用）
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
try:
    from PIL import Image
    im = Image.new("RGBA", (400, 400), (230, 230, 230, 255))
    for x in range(120, 280):
        for y in range(120, 280):
            im.putpixel((x, y), (200, 60, 90, 255))
    buf = io.BytesIO(); im.save(buf, "PNG"); PNG = buf.getvalue()
except Exception:
    pass
img_path = os.path.join(tempfile.gettempdir(), "mirror_bg34_test.png")
open(img_path, "wb").write(PNG)

COUNT = """(()=>{const c=document.getElementById('editCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]<128)n++;}return n;})()"""

def open_editor(pg):
    pg.goto(B + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234")
    pg.click("button.authSubmit"); pg.wait_for_load_state()
    pg.goto(B + "/bg-remove"); pg.wait_for_load_state()
    pg.wait_for_selector("#devicePick", state="attached")
    pg.set_input_files("#devicePick", img_path)
    pg.wait_for_selector("#canvasWrap")
    pg.wait_for_function("document.getElementById('editCanvas').width > 0")
    pg.wait_for_timeout(400)

def wrap_box(pg):
    return pg.evaluate("(()=>{const r=document.getElementById('canvasWrap').getBoundingClientRect();return [r.width,r.height];})()")

def cursor_px(pg, x, y):
    pg.mouse.move(x, y); pg.mouse.move(x + 1, y + 1)
    return pg.evaluate("parseFloat(document.getElementById('brushCursor').style.width)||0")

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

def stroke(pg, x0, y0, x1):
    pg.mouse.move(x0, y0); pg.mouse.down()
    for i in range(1, 21):
        pg.mouse.move(x0 + (x1 - x0) * i / 20, y0)
    pg.mouse.up()
    pg.wait_for_timeout(150)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    # スマホの幅
    ctx = br.new_context(viewport={"width": 390, "height": 664})
    pg = ctx.new_page(); open_editor(pg)
    w, h = wrap_box(pg)
    ok(w >= 350 and h >= 400, "スマホの幅：画像の表示が大きい（%d×%d。変更33までは約322×354）" % (w, h))
    ok(pg.evaluate("document.querySelector('.tool-row') !== null"), "操作ボタンは今までどおり画像の下にある")
    r = pg.evaluate("(()=>{const r=document.getElementById('canvasWrap').getBoundingClientRect();return [r.left,r.top];})()")
    cx, cy = r[0] + w / 2, r[1] + h * 0.4
    d1 = cursor_px(pg, cx, cy)
    for _ in range(3):
        ops(pg, '[data-action="zoom-in"]')     # 1.5倍×3 ＝ 約3.4倍
    pg.wait_for_timeout(150)
    d2 = cursor_px(pg, cx, cy)
    ok(d1 > 0 and abs(d1 - d2) <= 1.0, "拡大しても、丸の大きさは画面の上で同じ（全体 %.1fpx → 拡大後 %.1fpx）" % (d1, d2))
    # 同じ長さだけなぞると、拡大しているときのほうが、画像の上で消える範囲が狭い（細かく塗れる）
    ops(pg, '[data-action="zoom-fit"]'); pg.wait_for_timeout(150)
    before = pg.evaluate(COUNT)
    stroke(pg, cx - 40, cy, cx + 40)
    erased_fit = pg.evaluate(COUNT) - before
    ops(pg, '#undoBtn'); pg.wait_for_timeout(150)
    for _ in range(3):
        ops(pg, '[data-action="zoom-in"]')
    pg.wait_for_timeout(150)
    before = pg.evaluate(COUNT)
    stroke(pg, cx - 40, cy, cx + 40)
    erased_zoom = pg.evaluate(COUNT) - before
    ok(erased_fit > 0 and 0 < erased_zoom < erased_fit / 4,
       "拡大して同じ長さをなぞると、画像の上では細かく消える（全体 %d画素 → 拡大後 %d画素）" % (erased_fit, erased_zoom))
    ops(pg, '#undoBtn'); pg.wait_for_timeout(150)
    ok(pg.evaluate(COUNT) == before, "取り消しは今までどおり使える")
    label = pg.text_content("#brushLabel")
    pg.evaluate("(()=>{const r=document.getElementById('brushRange');r.value=String(Number(r.min)+10);r.dispatchEvent(new Event('input',{bubbles:true}));})()")
    d3 = cursor_px(pg, cx, cy)
    ok(abs(d3 - (float(pg.evaluate("document.getElementById('brushRange').min")) + 10)) <= 1.0 and pg.text_content("#brushLabel").endswith("px"),
       "「ブラシの大きさ」のつまみで、丸の大きさ（画面の上）を変えられる（%s → %.0fpx）" % (label, d3))
    ctx.close()
    # パソコンの幅（今までどおり）
    ctx = br.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page(); open_editor(pg)
    w, h = wrap_box(pg)
    ok(abs(w / h - 10 / 11) < 0.02 and w <= 430, "パソコンの幅：画像の表示は今までどおり（%d×%d）" % (w, h))
    ctx.close(); br.close()
print("結果: %d / %d" % (sum(res), len(res)))
