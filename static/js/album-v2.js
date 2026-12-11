/* ============================================================
   album-v2.js
   ------------------------------------------------------------
   ミラールームのアルバムと、新ストレージ（MirrorStorageV2）をつなぐ。
   PC版（mirror.html）とスマホ版（mobile-mirror.html）の両方で使う。

   ・アルバムの写真は MirrorStorageV2 の type:"album"（合成済みの写真を登録したもの）。
     新しい保存先は作らない。ストレージ画面の「アルバムに登録」と同じ保存先を使う。
   ・既存のアルバム画面の枠（#photo1〜4 / #mobile-photo1〜4）に、
     登録済みの写真を新しい順に最大4枚表示する。
     4枚ずつ最大5ページ（20枚）。「‹ ›」（スマホは左右になぞる操作も）で、
     ページを本のようにめくるアニメーションで切り替える。
   ・アルバムの「＋」ボタンから、ストレージ画面（合成済み）を開いて写真を1枚選ぶと、
     この画面に戻ってきてアルバムに登録される（元の合成済みの写真は消さない）。
   ・スロットの写真を押すと、HTMLにある大きな表示の枠（memorialScreen）へ写真を入れ、class="open" を付ける（見た目はCSSで決める）。
   ・デザイン（CSS・HTML）は変更しない。ボタンはここで作る。
   ============================================================ */

(function () {
  "use strict";

  const isMobile = !!document.getElementById("mobile-memorialArea");
  const prefix = isMobile ? "mobile-" : "";
  const SLOT_COUNT = 4;
  const FROM_ALBUM_KEY = "mirrorAlbumFromAdd";

  function area() {
    return document.getElementById(prefix + "memorialArea");
  }

  function v2() {
    const V2 = window.MirrorStorageV2;
    return V2 && typeof V2.list === "function" ? V2 : null;
  }

  // アルバムに登録済みの写真（新しい順）
  async function list() {
    const V2 = v2();
    if (!V2) throw new Error("window.MirrorStorageV2 が見つかりません");
    return V2.list({ type: "album" });
  }

  // ページ（4枚ずつ。無料版は20枚＝5ページ）
  let page = 0;
  let allPhotos = [];
  let turning = false;

  function pageCount() {
    const V2 = window.MirrorStorageV2;
    const limit = V2 && V2.ALBUM_FREE_LIMIT ? V2.ALBUM_FREE_LIMIT : SLOT_COUNT * 5;
    return Math.max(1, Math.ceil(limit / SLOT_COUNT));
  }

  // いまのページの4枚を、既存の枠（.photoSlot）の中へ入れる。枠のサイズ・見た目はCSSのまま
  function paint() {
    const photos = allPhotos.slice(page * SLOT_COUNT, page * SLOT_COUNT + SLOT_COUNT);
    for (let i = 1; i <= SLOT_COUNT; i++) {
      const slot = document.getElementById(prefix + "photo" + i);
      if (!slot) continue;
      slot.innerHTML = "";
      delete slot.dataset.albumIndex;
      const item = photos[i - 1];
      if (!item) continue;
      const img = document.createElement("img");
      img.src = item.dataUrl;
      img.alt = "アルバムの写真";
      slot.appendChild(img);
      slot.dataset.albumIndex = String(i - 1);
    }
    shown = photos;
    bindSlots();
    updateNav();
  }

  // 保存先から読み直して、いまのページを描く
  async function render() {
    try {
      allPhotos = await list();
    } catch (e) {
      allPhotos = [];
      console.error("album-v2.js: アルバムの写真を取得できませんでした:", e);
    }
    page = Math.min(page, pageCount() - 1);
    paint();
  }

  /* ---------- ページをめくる ----------
     ページの左端（とじ目）を軸に、本のページをめくるように回転させる。
     前のページが折れて消え、次のページが開いて現れる。 */
  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  async function turn(dir) {
    const next = page + dir;
    if (turning || next < 0 || next >= pageCount()) return;
    closeLarge();
    const pageEl = document.getElementById(prefix + "albumPage");
    if (!pageEl || reducedMotion() || typeof pageEl.animate !== "function") {
      page = next;
      paint();
      return;
    }
    turning = true;
    try {
      const OUT = dir > 0 ? -88 : 88;       // 次へ：左へ折れる／前へ：右へ折れる
      pageEl.style.transformOrigin = "left center";
      await pageEl.animate(
        [
          { transform: "perspective(900px) rotateY(0deg)", filter: "brightness(1)" },
          { transform: "perspective(900px) rotateY(" + OUT + "deg)", filter: "brightness(0.75)" }
        ],
        { duration: 220, easing: "ease-in", fill: "forwards" }
      ).finished;
      page = next;
      paint();
      await pageEl.animate(
        [
          { transform: "perspective(900px) rotateY(" + (-OUT) + "deg)", filter: "brightness(0.75)" },
          { transform: "perspective(900px) rotateY(0deg)", filter: "brightness(1)" }
        ],
        { duration: 260, easing: "ease-out", fill: "forwards" }
      ).finished;
    } catch (e) {
      /* アニメーションが途中で止まっても、表示だけは正しく保つ */
      page = next;
      paint();
    } finally {
      pageEl.getAnimations().forEach((a) => a.cancel());
      pageEl.style.transformOrigin = "";
      turning = false;
    }
  }

  // 「前へ」「次へ」とページ表示（1 / 5）。ボタンはここで作る（＋ボタンと同じ雰囲気）
  function updateNav() {
    const prev = document.getElementById(prefix + "albumPrevBtn");
    const nextBtn = document.getElementById(prefix + "albumNextBtn");
    const label = document.getElementById(prefix + "albumPageLabel");
    const total = pageCount();
    if (label) label.textContent = "\u2015 " + (page + 1) + " / " + total + " \u2015";
    if (prev) { prev.disabled = page <= 0; prev.style.opacity = page <= 0 ? "0.35" : "1"; }
    if (nextBtn) { nextBtn.disabled = page >= total - 1; nextBtn.style.opacity = page >= total - 1 ? "0.35" : "1"; }
  }

  // 色は、アルバムの革・金縁に合わせた茶色系
  const BROWN = "rgba(122,86,52,0.88)";
  const CREAM = "#f6e8c8";

  function addNav() {
    const vision = document.getElementById(prefix + "memorialVision");
    if (!vision || document.getElementById(prefix + "albumPrevBtn")) return;
    const size = isMobile ? 22 : 30;
    const font = isMobile ? 14 : 18;
    const btnCss =
      "position:absolute;top:50%;transform:translateY(-50%);z-index:1000;" +
      "width:" + size + "px;height:" + size + "px;padding:0;border-radius:50%;" +
      "border:2px solid " + CREAM + ";background:" + BROWN + ";color:" + CREAM + ";" +
      "font-size:" + font + "px;font-weight:700;line-height:1;cursor:pointer;" +
      "box-shadow:0 1px 3px rgba(0,0,0,0.35);";
    const mk = (id, text, label, side, dir) => {
      const b = document.createElement("button");
      b.id = prefix + id; b.type = "button"; b.textContent = text;
      b.setAttribute("aria-label", label);
      b.style.cssText = btnCss + side + ":3px;";
      b.addEventListener("click", (e) => { e.stopPropagation(); turn(dir); });
      vision.appendChild(b);
    };
    mk("albumPrevBtn", "‹", "前のページ", "left", -1);
    mk("albumNextBtn", "›", "次のページ", "right", 1);

    // ページ表示（上のまんなか）
    const label = document.createElement("span");
    label.id = prefix + "albumPageLabel";
    label.style.cssText =
      "position:absolute;top:2px;left:50%;transform:translateX(-50%);z-index:1000;" +
      "color:" + BROWN + ";font-family:Georgia,'Times New Roman',serif;" +
      "font-size:" + (isMobile ? 10 : 13) + "px;font-weight:700;letter-spacing:0.12em;" +
      "pointer-events:none;white-space:nowrap;";
    vision.appendChild(label);

    // スマホ：左右になぞってもめくれる
    const pageEl = document.getElementById(prefix + "albumPage");
    if (pageEl) {
      let x0 = null;
      pageEl.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; }, { passive: true });
      pageEl.addEventListener("touchend", (e) => {
        if (x0 === null) return;
        const dx = e.changedTouches[0].clientX - x0;
        x0 = null;
        if (Math.abs(dx) > 50) turn(dx < 0 ? 1 : -1);
      }, { passive: true });
    }
  }

  /* ---------- 写真を押すと大きく見せる ----------
     スロットの写真を押すと、HTMLにある大きな表示の枠（memorialScreen）に
     同じ写真を大きく出す。もう一度押す（または Esc）と閉じる。
     枠の位置・大きさ・背景などの見た目は、すべてCSS側（#memorialScreen）で決める。
     HTML側の構成：memorialScreen の中に、写真用の img#albumInner と、枠の画像 img#memorialFrame。
     JSは「開いているとき」に img#albumInner へ写真を入れて、枠（memorialScreen）へ class="open" を付けるだけ。
     閉じるときは class を外して、写真を外す。 */
  let shown = [];

  function screenEl() {
    return (
      document.getElementById(prefix + "memorialScreen") ||
      document.getElementById(prefix + "memolialScreen")   // スマホ版HTMLの綴り
    );
  }

  // 大きな表示の中の写真（img#albumInner）。HTMLに無いときだけ、ここで作る
  function innerEl(screen) {
    let img = document.getElementById(prefix + "albumInner");
    if (!img) {
      img = document.createElement("img");
      img.id = prefix + "albumInner";
      img.alt = "";
      screen.insertBefore(img, screen.firstChild);
    }
    return img;
  }

  // 大きな表示は、アルバムと「入れかわり」で出す。
  //   開く：アルバムの場所の中心に大きな表示を出し、アルバムはいったん消す。
  //   閉じる：大きな表示を消して、アルバムを元どおり出す。
  // PC版・スマホ版で同じ動き。
  function closeLarge(restoreAlbum) {
    const el = screenEl();
    if (!el || !el.classList.contains("open")) return;
    el.classList.remove("open");
    el.style.left = "";
    el.style.top = "";
    innerEl(el).removeAttribute("src");
    if (restoreAlbum !== false) {
      const a = area();
      if (a) a.classList.add("open");
    }
  }

  // 大きな表示の位置の基準になる枠。PC のミラールームを舞台ごと縮めているとき（pc-stage.css の #roomCamera）は、
  // その舞台。それ以外（スマホ版など）は画面そのもの（今まで通り）。
  function stageBox(el) {
    const stage = document.body && document.body.classList.contains("pcStageRoom") ? el.closest("#roomCamera") : null;
    if (stage && stage.offsetWidth > 0) {
      const t = getComputedStyle(stage).transform;
      if (t && t !== "none") {
        const r = stage.getBoundingClientRect();
        return { left: r.left, top: r.top, scale: r.width / stage.offsetWidth };
      }
    }
    return { left: 0, top: 0, scale: 1 };
  }

  function openLarge(item) {
    const el = screenEl();
    const a = area();
    if (!el || !item) return;

    // アルバムの中心の位置を、消す前に控える
    let cx = null, cy = null;
    if (a) {
      const r = a.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        cx = r.left + r.width / 2;
        cy = r.top + r.height / 2;
      }
    }

    const img = innerEl(el);
    img.src = item.dataUrl;
    img.alt = "アルバムの写真（拡大）";
    el.classList.add("open");

    // アルバムの中心に合わせる（画面からはみ出さない範囲で）
    if (cx !== null) {
      // PC画面を舞台ごと縮めているとき（pc-stage.css）は、見た目の大きさと、位置の基準（舞台）が変わる。
      // 画面の上の位置で計算してから、舞台の中の位置に直す。縮めていないとき（スマホ版など）は今まで通り。
      const box = stageBox(el);
      const w = el.offsetWidth * box.scale, h = el.offsetHeight * box.scale, m = 8;
      const x = Math.min(Math.max(cx, w / 2 + m), Math.max(window.innerWidth - w / 2 - m, w / 2 + m));
      const y = Math.min(Math.max(cy, h / 2 + m), Math.max(window.innerHeight - h / 2 - m, h / 2 + m));
      el.style.left = (x - box.left) / box.scale + "px";
      el.style.top = (y - box.top) / box.scale + "px";
    }
    if (a) a.classList.remove("open");   // アルバムはいったん消す
  }

  function bindSlots() {
    for (let i = 1; i <= SLOT_COUNT; i++) {
      const slot = document.getElementById(prefix + "photo" + i);
      if (!slot || slot.dataset.albumBound === "1") continue;
      slot.dataset.albumBound = "1";
      slot.addEventListener("click", (e) => {
        const item = shown[Number(slot.dataset.albumIndex)];
        if (!item) return;           // 空の枠は何もしない
        e.stopPropagation();
        const el = screenEl();
        if (el && el.classList.contains("open")) closeLarge(true);
        else openLarge(item);
      });
    }
    const el = screenEl();
    if (el && el.dataset.albumBound !== "1") {
      el.dataset.albumBound = "1";
      el.addEventListener("click", () => closeLarge(true));
    }
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeLarge(true);
  });

  // 大きな表示の外側（暗くなっている所）を押しても閉じる
  document.addEventListener("click", (e) => {
    const el = screenEl();
    if (el && el.classList.contains("open") && !el.contains(e.target)) closeLarge(true);
  });

  // アルバムの「＋」：ストレージ画面（合成済み）へ行って、写真を1枚選んでもらう
  function addAddButton() {
    const vision = document.getElementById(prefix + "memorialVision");
    if (!vision || document.getElementById(prefix + "albumAddBtn")) return;

    const btn = document.createElement("button");
    btn.id = prefix + "albumAddBtn";
    btn.type = "button";
    btn.textContent = "＋";
    btn.setAttribute("aria-label", "合成済みの写真をアルバムに追加");
    btn.style.cssText =
      "position:absolute;right:4px;bottom:4px;z-index:1000;width:" + (isMobile ? "24px" : "32px") +
      ";height:" + (isMobile ? "24px" : "32px") + ";padding:0;border-radius:50%;" +
      "border:2px solid #f6e8c8;background:rgba(122,86,52,0.88);box-shadow:0 1px 3px rgba(0,0,0,0.35);" +
      "color:#f6e8c8;font-size:" + (isMobile ? "14px" : "18px") + ";font-weight:700;line-height:1;cursor:pointer;";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      // ストレージ画面から戻ってきたとき（選ばずに戻った場合も）、アルバムの部屋へ戻すための目印
      try { sessionStorage.setItem(FROM_ALBUM_KEY, "1"); } catch (err) { /* 無視 */ }
      const returnUrl = window.location.origin + window.location.pathname;
      window.location.href =
        "/storage-place?target=album&return=" + encodeURIComponent(returnUrl);
    });
    vision.appendChild(btn);
  }

  // ストレージ画面から戻ってきた：選ばれた合成済みの写真をアルバムに登録する
  async function handleReturn() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("target") !== "album") return false;
    const imageId = params.get("imageId");
    if (!imageId) return false;

    // 再読み込みで二重に登録しないよう、先にURLを元に戻す
    window.history.replaceState({}, "", window.location.pathname);

    try {
      const V2 = window.MirrorStorageV2;
      if (!V2 || typeof V2.addCompositeToAlbum !== "function") {
        throw new Error("window.MirrorStorageV2 が見つかりません");
      }
      const result = await V2.addCompositeToAlbum(imageId);
      if (result.already) alert("この写真はすでにアルバムに登録されています。");
    } catch (e) {
      console.error("album-v2.js: アルバムへの登録に失敗しました:", e);
      alert(e && e.code === "ALBUM_FULL"
        ? "アルバムがいっぱいです（" + window.MirrorStorageV2.ALBUM_FREE_LIMIT + "枚まで）。"
        : "アルバムに登録できませんでした。もう一度お試しください。");
    }
    return true;
  }

  async function init() {
    if (!area()) return;
    addAddButton();
    addNav();
    const registered = await handleReturn();
    let cameBack = registered;
    try {
      if (sessionStorage.getItem(FROM_ALBUM_KEY) === "1") {
        cameBack = true;
        sessionStorage.removeItem(FROM_ALBUM_KEY);
      }
    } catch (err) { /* 無視 */ }
    await render();
    // アルバムの「＋」から出かけて戻ってきたときは、アルバムのある場所で、アルバムを開いた状態にする
    if (cameBack) {
      // スマホ版は、アルバムが「右の部屋」にある。初期表示（中央＝鏡）のままだと
      // 鏡の画面に戻ってしまうので、右の部屋へ切り替える
      if (isMobile && typeof window.showMobilePage === "function") window.showMobilePage("right");
      setTimeout(() => area().classList.add("open"), 0);
    }
  }

  // アルバム本体を閉じる/開くボタンを押したら、大きな表示は閉じる
  const albumToggle = document.getElementById(prefix + "albumBtn");
  if (albumToggle) albumToggle.addEventListener("click", () => closeLarge(false));

  window.MirrorAlbum = { list, render, turn };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
