"""変更38・39：背景透明化（/bg-remove）の「AIで切り抜く」
  変更39：スマホは下の段（いつも見える所）に「AIで切り抜く／取り消し／ルナに預ける」。
          パソコンは「取り消し」の列に「AIで切り抜く／取り消し／ルナに預ける」。右上の×は今までどおり案内所へ、案内所に🏠（ホーム）を足す
  ・「背景を透明化する」（色で消す）の横に「AIで切り抜く」がある（パソコンの幅・スマホの幅）
  ・押すまでは、AIの部品・本体を一切読み込まない
  ・押すと、AIが残すと判断した所だけが残り、背景が透明になる
  ・「取り消し」で元に戻せる。AIのあとも「消す」「戻す」で直せる
  ・AIの本体が読めないときは、日本語で知らせて、ボタンがまた押せるようになる
  ・今までの「背景を透明化する」も、今までどおり動く

  ※ 本物のAI（約44MB）は使わず、点検用の小さな代わり（赤いところを残すだけ）を使う。
    AIを動かす部品（onnxruntime-web）は、環境変数 ORT_DIST にフォルダがあればそこから、
    なければ cdn.jsdelivr.net から読む（インターネットが必要）。
"""
import sys, os, base64, tempfile
from playwright.sync_api import sync_playwright
B = sys.argv[1]
res = []
def ok(c, m): res.append(bool(c)); print(("OK  " if c else "NG  ") + m, flush=True)

# 点検用のAI：入力の赤（R）をそのまま出す（赤いところ＝残す、青いところ＝消す）
DUMMY = base64.b64decode(
    "CAg6lQEKIgoFaW5wdXQKAnN0CgJlbgoCYXgSBm91dHB1dCIFU2xpY2USAWQqCwgBEAc6AQBCAnN0KgsIARAHOgEBQgJlbioLCAEQBzoBAUICYXhaIQoF"
    "aW5wdXQSGAoWCAESEgoCCAEKAggDCgMIgAgKAwiACGIiCgZvdXRwdXQSGAoWCAESEgoCCAEKAggBCgMIgAgKAwiACEIECgAQDQ==")
ORT_DIST = os.environ.get("ORT_DIST", "")

from PIL import Image
im = Image.new("RGBA", (400, 400), (0, 0, 255, 255))           # 背景：青
for y in range(100, 300):
    for x in range(120, 280):
        im.putpixel((x, y), (255, 0, 0, 255))                    # 服：赤（160×200 = 32000px）
img_path = os.path.join(tempfile.gettempdir(), "mirror_bg38_test.png")
im.save(img_path, "PNG")
BG_PX = 400 * 400 - 160 * 200

TRANSPARENT = """(()=>{const c=document.getElementById('editCanvas');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
let n=0;for(let i=3;i<d.length;i+=4){if(d[i]<128)n++;}return n;})()"""
ALPHA_AT = """([x,y])=>document.getElementById('editCanvas').getContext('2d').getImageData(x,y,1,1).data[3]"""

def open_editor(pg):
    pg.goto(B + "/auth/login"); pg.fill("input[name=email]", "a@example.com"); pg.fill("input[name=password]", "apass1234")
    pg.click("button.authSubmit"); pg.wait_for_load_state()
    pg.goto(B + "/bg-remove"); pg.wait_for_load_state()
    pg.wait_for_selector("#devicePick", state="attached")
    pg.set_input_files("#devicePick", img_path)
    pg.wait_for_function("document.getElementById('editCanvas') && document.getElementById('editCanvas').width > 0")
    pg.wait_for_timeout(500)

def is_mobile(pg):
    return pg.evaluate("!!document.getElementById('sheetOpen') && getComputedStyle(document.getElementById('modeBar')).display !== 'none'")

def ops(pg, sel):
    """操作の板の中のボタンを押す（スマホの幅では板を開いて押し、出たままなら閉じる）"""
    m = is_mobile(pg)
    if m:
        pg.click('#sheetOpen'); pg.wait_for_timeout(350)
    pg.click(sel)
    if m:
        pg.wait_for_timeout(350)
        if pg.evaluate("document.querySelector('.editor-card').dataset.ui === 'ops'"):
            pg.click('#sheetClose'); pg.wait_for_timeout(350)

def to_screen(pg, x, y):
    r = pg.evaluate("(()=>{const e=document.getElementById('editCanvas');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    return r[0] + (x + 0.5) / 400 * r[2], r[1] + (y + 0.5) / 400 * r[3]

def drag(pg, x0, y0, x1, y1, steps=12):
    pg.mouse.move(x0, y0); pg.mouse.down()
    for i in range(1, steps + 1):
        pg.mouse.move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
    pg.mouse.up(); pg.wait_for_timeout(450)

def wait_ai(pg):
    pg.wait_for_function("document.getElementById('aiBtn') && !document.getElementById('aiBtn').disabled", timeout=120000)

BOX = "(s)=>{const e=document.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect();return {l:r.left,t:r.top,w:r.width,h:r.height,b:r.bottom}}"
def box(pg, sel): return pg.evaluate("(%s)('%s')" % (BOX, sel))

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for (w, h, mobile) in [(1280, 900, False), (390, 664, True)]:
        tag = "スマホ%d×%d" % (w, h) if mobile else "パソコン%d×%d" % (w, h)
        ctx = br.new_context(viewport={"width": w, "height": h}, has_touch=mobile, is_mobile=mobile)
        state = {"model": "ok"}
        ext = []
        def route_ext(route, request):
            u = request.url
            ext.append(u)
            if "huggingface.co" in u:
                if state["model"] == "ok":
                    route.fulfill(body=DUMMY, headers={"access-control-allow-origin": "*", "content-type": "application/octet-stream"})
                else:
                    route.fulfill(status=404, body="not found", headers={"access-control-allow-origin": "*"})
            elif "cdn.jsdelivr.net" in u and ORT_DIST:
                f = u.split("/dist/")[1].split("?")[0]
                ct = "application/wasm" if f.endswith(".wasm") else "text/javascript"
                route.fulfill(path=os.path.join(ORT_DIST, f), headers={"content-type": ct, "access-control-allow-origin": "*"})
            else:
                route.continue_()
        ctx.route("https://huggingface.co/**", route_ext)
        ctx.route("https://cdn.jsdelivr.net/**", route_ext)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        open_editor(pg)

        AI = "#aiBtn2" if mobile else "#aiBtn"
        ST = "#aiStatus2" if mobile else "#aiStatus"
        SAVE = "#saveBtn2" if mobile else "#saveBtn"
        def press_ai():
            pg.click(AI)                                     # スマホでも板を開かずに押せる
        # ボタンの並び
        ok(pg.locator(AI).count() == 1 and pg.text_content(AI) == "AIで切り抜く" and not pg.is_disabled(AI) and pg.is_visible(AI),
           "%s：「AIで切り抜く」が見えていて押せる" % tag)
        if mobile:
            b1, b2, b3 = box(pg, "#aiBtn2"), box(pg, "#undoBtn2"), box(pg, "#saveBtn2")
            ok(pg.is_visible("#undoBtn2") and pg.is_visible("#saveBtn2") and abs(b1["t"] - b2["t"]) < 2 and abs(b2["t"] - b3["t"]) < 2
               and b1["l"] < b2["l"] < b3["l"] and b3["l"] + b3["w"] <= w and b1["b"] <= h,
               "%s：下の段に「AIで切り抜く」「取り消し」「ルナに預ける」が1列に並び、画面に収まる" % tag)
            ok(pg.text_content("#saveBtn2") == "ルナに預ける" and not pg.is_visible("#aiBtn") and pg.locator("#modeTool").count() == 0,
               "%s：板の中にはAIのボタンを出さない（下の段だけ）" % tag)
            pg.click("#sheetOpen"); pg.wait_for_timeout(400)
            u, s_ = box(pg, "#undoBtn"), box(pg, "#saveBtn")
            ok(pg.is_visible("#saveBtn") and abs(u["t"] - s_["t"]) < 2 and s_["l"] > u["l"],
               "%s：板の中では「取り消し」の横に「ルナに預ける」" % tag)
            pg.click("#sheetClose"); pg.wait_for_timeout(400)
        else:
            a_, u, s_ = box(pg, "#aiBtn"), box(pg, "#undoBtn"), box(pg, "#saveBtn")
            ok(abs(a_["t"] - u["t"]) < 2 and abs(u["t"] - s_["t"]) < 2 and a_["l"] < u["l"] < s_["l"],
               "%s：「取り消し」の列に「AIで切り抜く」「取り消し」「ルナに預ける」の順" % tag)
            ok(pg.text_content("#saveBtn") == "ルナに預ける" and not pg.is_visible("#modeBar"), "%s：保存のボタンは「ルナに預ける」" % tag)
        ok("ストレージへ保存" not in pg.content(), "%s：「ストレージへ保存」の文字は残っていない" % tag)
        ok(pg.get_attribute("a.icon-btn", "href") == "/storage-place", "%s：右上の×は今までどおりルナの案内所へ" % tag)
        ok(not ext, "%s：押すまでは、AIの部品も本体も読み込まない" % tag)

        # AIの本体が読めない場合
        state["model"] = "ng"
        press_ai(); wait_ai(pg)
        msg = pg.text_content(ST)
        ok("AIで切り抜けませんでした" in msg and pg.evaluate(TRANSPARENT) == 0,
           "%s：AIが読めないときは日本語で知らせ、画像は変わらない（%s）" % (tag, msg[:40]))
        ok(not pg.is_disabled(AI) and (not mobile or pg.is_visible(ST)), "%s：失敗のあと、また押せる（スマホは下の段の上に知らせが見える）" % tag)

        # AIで切り抜く
        state["model"] = "ok"
        press_ai(); wait_ai(pg)
        n = pg.evaluate(TRANSPARENT)
        a_bg = pg.evaluate("(%s)([20,20])" % ALPHA_AT); a_fg = pg.evaluate("(%s)([200,200])" % ALPHA_AT)
        ok(abs(n - BG_PX) < BG_PX * 0.03 and a_bg == 0 and a_fg == 255,
           "%s：背景だけが透明になり、服は残る（透明 %d px／背景 %d px）" % (tag, n, BG_PX))
        ok(pg.is_hidden(ST), "%s：終わったら状態の表示は消える" % tag)
        ok(not pg.is_disabled(SAVE), "%s：「ルナに預ける」が押せるようになる" % tag)
        ok(any("isnet-general-use-q8.onnx" in u for u in ext) and any("ort.all.min.js" in u for u in ext),
           "%s：押したときに、AIの部品と本体を読み込んだ" % tag)

        # 取り消し
        undo = "#undoBtn2" if mobile else "#undoBtn"
        pg.click(undo); pg.wait_for_timeout(300)
        ok(pg.evaluate(TRANSPARENT) == 0, "%s：「取り消し」で、AIの前に戻る" % tag)

        # もう一度（2回目は読み込み済み）→ 消す・戻すで直せる
        before = len([u for u in ext if "huggingface" in u])
        press_ai(); wait_ai(pg)
        n1 = pg.evaluate(TRANSPARENT)
        ok(abs(n1 - BG_PX) < BG_PX * 0.03 and len([u for u in ext if "huggingface" in u]) == before,
           "%s：2回目は、AIの本体を読み込み直さない" % tag)
        cx, cy = to_screen(pg, 150, 200)
        drag(pg, cx, cy, cx + 40, cy)                         # 「消す」：服の上をなぞる
        n2 = pg.evaluate(TRANSPARENT)
        ok(n2 > n1, "%s：AIのあとも「消す」で消せる（%d → %d）" % (tag, n1, n2))
        if mobile:
            pg.click("#sheetOpen"); pg.wait_for_timeout(350); pg.click('[data-action="tool"][data-value="restore"]'); pg.wait_for_timeout(400)
        else:
            pg.click('[data-action="tool"][data-value="restore"]')
        cx, cy = to_screen(pg, 30, 30)
        drag(pg, cx, cy, cx + 40, cy)                         # 「戻す」：背景の上をなぞる
        n3 = pg.evaluate(TRANSPARENT)
        ok(n3 < n2, "%s：AIのあとも「戻す」で戻せる（%d → %d）" % (tag, n2, n3))

        # 今までの「背景を透明化する」
        ops(pg, "#resetBtn"); pg.wait_for_timeout(300)
        ok(pg.evaluate(TRANSPARENT) == 0, "%s：「元に戻す」で全部戻る" % tag)
        ops(pg, "#applyBtn"); pg.wait_for_timeout(800)
        ok(pg.evaluate(TRANSPARENT) > BG_PX * 0.9 and pg.text_content("#applyBtn") == "背景を透明化する",
           "%s：今までの「背景を透明化する」も、今までどおり動く" % tag)
        ok(not errs, "%s：画面のエラーなし %s" % (tag, errs[:2]))
        pg.click("a.icon-btn"); pg.wait_for_load_state()
        ok(pg.url.rstrip("/").endswith("storage-place"), "%s：×を押すとルナの案内所へ（%s）" % (tag, pg.url))
        pg.wait_for_selector("#homeBtn"); pg.wait_for_timeout(300)
        hb = box(pg, "#homeBtn")
        ok(pg.is_visible("#homeBtn") and hb["w"] >= 30 and hb["t"] >= 0 and hb["l"] + hb["w"] <= w,
           "%s：案内所の右上に🏠（ホーム）が見えている（大きさ%dpx）" % (tag, hb["w"]))
        pg.click("#homeBtn"); pg.wait_for_load_state()
        ok(pg.url.rstrip("/").endswith("/smartphone"), "%s：🏠を押すと疑似スマホのホーム画面に戻る（%s）" % (tag, pg.url))
        ctx.close()
    br.close()

print("結果: %d / %d OK" % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
