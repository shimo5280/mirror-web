/* ============================================================
   storage-place.js
   ------------------------------------------------------------
   「ルナがいる保管庫」（表側）と「新ストレージ」（裏側）を
   つなぐための処理。

   新ストレージ版（ストレージプロジェクト）：
   ・ユーザー画像は旧 window.MirrorStorage（mirror-shared.js / MirrorDB）を
     使わず、新しい window.MirrorStorageV2（mirror-storage-v2.js）だけを使う。
   ・画像の種類は V2 の person（人物）/ outfit（服）/ composite（合成済み）。
     タブは 素材 = person + outfit、合成済み = composite で表示する。
     アルバムは type "album"（合成済みの写真を登録したもの）で表示する。
   ・「＋ 服・素材を追加」は MirrorStorageV2.registerOutfit(dataUrl) で保存する。

   守っていること：
   ・画像の実データ（dataUrlなど）は一切ここに保存しない。
     常に window.MirrorStorageV2（mirror-storage-v2.js）へ問い合わせる。
   ・ここが持つのは「今どのIDを選んでいるか／どのカテゴリを
     見ているか」という状態だけ。
   ・キャラクター・背景・枠の見た目（CSS）は変更しない。
     枠の中身（画像の有無・選択中かどうか）と枠の数だけを
     JSで切り替える。

   今回追加した内容：
   ・ストレージ切替タブ（素材／合成済み／アルバム）
     - 素材    : type "person" / "outfit"（人物・服など、合成前の元画像）
     - 合成済み : type "composite"（合成済みの完成画像）
     - アルバム : type "album"（合成済みの写真をアルバムに登録したもの）
   ・一覧はページ切り替え方式（1ページ PAGE_SIZE 枚）。#ClothesPager の
     「◀ 現在ページ / 総ページ数 ▶」で切り替え、ページはタブごとに覚えておく
   ・画像を選択中にすると「削除」ボタンを表示。確認後、MirrorStorageV2.remove(id)
     で削除する（共通素材は本人の画像ではないため削除できない）
   ・合成アプリ（LUNA側）からの「画像を選ぶ」呼び出しは
     target/return による従来の絞り込みと確定処理をそのまま維持
   ・「素材」タブを見ているときだけ「＋ 服・素材を追加」ボタンを表示。
     端末の画像を選ぶと MirrorStorageV2.registerOutfit(dataUrl) で
     服画像（type:"outfit"）として保存する。「＋ 人物を追加」は
     MirrorStorageV2.registerPerson(dataUrl) で人物画像（type:"person"）として保存する
   ・スマホ用の画面（/mobile-storage-place。<body data-layout="mobile">）でも、
     このファイルをそのまま使う。スマホ用の画面のときだけ（IS_MOBILE_PAGE）、
     - 「素材」の中で 人物 / 服・素材 を切り替えて表示する（#materialTypeSwitch）
     - ページ切り替えをせず、全部を2列に並べて縦にずらして見る
     - 枚数を表示する（#storageCountLabel）、「案内」の画面を開閉する（#lunaGuide）
     PC用の画面（/storage-place）の見た目と動きは、これまでと同じ。
   ============================================================ */

(function () {
  "use strict";

  // 1ページに表示する枚数。一覧の表示領域（max-height: 40vh）にPC・スマホとも
  // 1段（横2枠）がスクロールなしで収まるため、1ページ＝2枚とする。
  // 画像が少ないときも保管庫らしく見えるよう、各ページは常にこの数だけ枠を出す。
  const PAGE_SIZE = 2;

  // どの入り口から開かれたかで、表示する画像の種類を切り替える。
  // 例: シンプル合成の「合成素材」から開いた場合は target=outfit → 服画像。
  const TYPE_FOR_TARGET = {
    outfit: "outfit",
    outfit1: "outfit",
    outfit2: "outfit",
    profile: "person",
    // ミラールームのアルバムから「合成済みの写真を選んで追加」するときの入り口
    album: "composite"
  };

  // ストレージ切替タブ。MirrorStorageV2 の画像種類（type）だけで絞り込み、
  // 新しい保存項目は増やさない。
  const CATEGORY_DEFS = {
    material: { types: ["person", "outfit"] }, // 合成前に使う元画像（人物・服）
    composed: { types: ["composite"] },         // 合成済みの完成画像
    album: { types: ["album"] }                 // 合成済みの写真を登録したアルバム用の画像
  };
  const DEFAULT_CATEGORY = "material";

  const params = new URLSearchParams(window.location.search);
  const target = params.get("target");
  const returnUrl = params.get("return");

  // スマホ用の画面（mobile-storage-place.html）かどうか。PC用の画面では常に false
  const IS_MOBILE_PAGE = !!(document.body && document.body.dataset.layout === "mobile");

  const state = {
    items: [],       // ストレージから取得した画像（カテゴリ・型で絞り込み済み）
    selectedId: null,
    // アルバムから合成済みの写真を選びに来たときは、最初から「合成済み」タブを開く
    category: target === "album" ? "composed" : DEFAULT_CATEGORY,
    // タブごとの表示中ページ（0始まり）。タブを切り替えて戻っても同じページを開く
    pageByCategory: { material: 0, composed: 0, album: 0 },
    imageType: TYPE_FOR_TARGET[target] || "outfit",
    // 呼び出し元（シンプル合成など）から開かれた場合だけ、
    // 「これに決める」を出して選んだ画像を持って戻れるようにする
    pickMode: !!returnUrl,
    target: target || "outfit",
    returnUrl: returnUrl || null,
    // スマホ用の画面だけで使う：「素材」タブで、人物と服・素材のどちらを見ているか
    materialType: TYPE_FOR_TARGET[target] === "person" ? "person" : (TYPE_FOR_TARGET[target] === "outfit" ? "outfit" : "person")
  };

  // 今の画面に並べる画像。スマホ用の画面で「素材」を見ているときだけ、
  // 人物 / 服・素材 の切り替えでさらに絞る（データそのものは変えない。表示だけ）
  function visibleItems() {
    if (IS_MOBILE_PAGE && state.category === "material" && !state.pickMode) {
      return state.items.filter((i) => i.type === state.materialType);
    }
    return state.items;
  }

  // 1枠分のボタンをつくる（見た目は元の静的HTMLと同じ構造）
  function buildSlotEl(item, index) {
    const slot = document.createElement("button");
    slot.type = "button";
    slot.dataset.slot = String(index);

    const label = document.createElement("span");
    label.className = "storageSelectedLabel";
    label.textContent = "選択中";

    if (item) {
      slot.className = "storageSlot filled" + (item.id === state.selectedId ? " selected" : "");
      slot.dataset.imageId = item.id;

      const img = document.createElement("img");
      img.className = "storageSlotImg";
      img.src = item.dataUrl;
      img.alt = item.label || (
        item.type === "person" ? "人物の画像" :
        item.type === "composite" ? "合成済みの画像" :
        item.type === "album" ? "アルバムの写真" : "服の画像"
      );

      slot.appendChild(img);
      slot.appendChild(label);
    } else {
      slot.className = "storageSlot empty";
      slot.appendChild(label);
    }

    return slot;
  }

  /* ---------------- 描画 ---------------- */

  /* ---------------- ページ管理 ---------------- */

  function totalPages() {
    if (IS_MOBILE_PAGE) return 1; // スマホ用の画面はページを分けない
    return Math.max(1, Math.ceil(visibleItems().length / PAGE_SIZE));
  }

  function currentPage() {
    return state.pageByCategory[state.category] || 0;
  }

  // 画像が減ってページ数が縮んだときなどに、範囲内のページへ収める
  function clampPage() {
    const page = Math.min(Math.max(currentPage(), 0), totalPages() - 1);
    state.pageByCategory[state.category] = page;
  }

  // 指定IDの画像が載っているページへ移動する（追加直後の画像を見せるため）
  function goToPageOf(id) {
    const index = visibleItems().findIndex((i) => i.id === id);
    if (index >= 0) state.pageByCategory[state.category] = Math.floor(index / PAGE_SIZE);
  }

  // 今のページの画像だけで枠を作り直す（1ページ PAGE_SIZE 枠、足りない分は空枠）
  function renderSlots() {
    const collection = document.getElementById("ClothesCollection");
    if (!collection) return;

    const list = visibleItems();
    // スマホ用の画面：全部を並べる（空のときも保管庫らしく見えるよう、空の枠を2つ出す）
    const count = IS_MOBILE_PAGE ? Math.max(list.length, 2) : PAGE_SIZE;
    const start = IS_MOBILE_PAGE ? 0 : currentPage() * PAGE_SIZE;
    const frag = document.createDocumentFragment();
    for (let i = 0; i < count; i++) {
      frag.appendChild(buildSlotEl(list[start + i] || null, start + i));
    }

    collection.innerHTML = "";
    collection.appendChild(frag);
  }

  // 「◀ 現在ページ / 総ページ数 ▶」
  function renderPager() {
    const pager = document.getElementById("ClothesPager");
    if (!pager) return;
    if (IS_MOBILE_PAGE) return; // スマホ用の画面にはページ切り替えがない（操作ボタンの表示は renderMobileActions）
    pager.style.display = "flex";

    const page = currentPage();
    const total = totalPages();
    const label = document.getElementById("clothesPageLabel");
    const prevBtn = document.getElementById("clothesPrevBtn");
    const nextBtn = document.getElementById("clothesNextBtn");
    if (label) label.textContent = (page + 1) + " / " + total;
    if (prevBtn) prevBtn.disabled = page <= 0;
    if (nextBtn) nextBtn.disabled = page >= total - 1;
  }

  // 「削除」は、本人の画像を選択中のときだけ表示する
  // （共通素材(Cloudinary)は本人のV2ストレージの画像ではないため出さない）
  function renderDeleteButton() {
    const btn = document.getElementById("lunaDeleteBtn");
    if (!btn) return;
    const selected = state.items.find((i) => i.id === state.selectedId);
    // アルバムは思い出を残す場所なので、ここからは削除できない（追加だけ）
    btn.style.visibility =
      selected && !selected.isShared && state.category !== "album" ? "visible" : "hidden";
  }

  // 「アルバムに登録」：合成済みタブで合成済みの写真を選択中のときだけ表示する。
  // ボタンはここで作る（HTML・CSSは変更しない。見た目は「削除」ボタンに合わせる）
  // アルバムは追加だけで取り消せないので、登録の前に必ず確認を出す。
  // 「現在の枚数」と「登録後の枚数」を見せて、間違えにくくする。
  // 登録してよければ true。すでに登録済み・満杯・キャンセルなら false。
  async function confirmAlbumAdd(compositeId) {
    const V2 = window.MirrorStorageV2;
    if (!V2 || typeof V2.list !== "function") return false;
    const limit = V2.ALBUM_FREE_LIMIT;
    let albums;
    try {
      albums = await V2.list({ type: "album" });
    } catch (e) {
      console.error("storage-place.js: アルバムの枚数を確認できませんでした:", e);
      alert("アルバムを確認できませんでした。もう一度お試しください。");
      return false;
    }
    if (albums.some((a) => a.id === "album_" + compositeId)) {
      alert("この写真はすでにアルバムに登録されています。");
      return false;
    }
    if (albums.length >= limit) {
      alert("アルバムがいっぱいです（" + limit + "枚まで）。");
      return false;
    }
    return confirm(
      "この写真をアルバムに登録しますか？\n\n" +
      "※ アルバムの写真は、登録すると取り消せません。\n" +
      "現在 " + albums.length + " / " + limit + " 枚  →  登録後 " +
      (albums.length + 1) + " / " + limit + " 枚"
    );
  }

  function ensureAlbumAddButton() {
    let btn = document.getElementById("lunaAlbumAddBtn");
    if (btn) return btn;

    const anchor = document.getElementById("lunaDeleteBtn");
    if (!anchor || !anchor.parentNode) return null;

    btn = document.createElement("button");
    btn.id = "lunaAlbumAddBtn";
    btn.type = "button";
    btn.textContent = "アルバムに登録";
    btn.style.cssText =
      "margin-left:6px;padding:6px 16px;border-radius:999px;" +
      "border:2px solid rgba(255,255,255,0.85);background:rgba(15,60,110,0.65);" +
      "backdrop-filter:blur(4px);color:white;font-size:13px;font-weight:700;" +
      "cursor:pointer;display:none;";
    anchor.parentNode.insertBefore(btn, anchor);

    btn.addEventListener("click", async () => {
      const selected = state.items.find((i) => i.id === state.selectedId);
      if (!selected || selected.type !== "composite") return;
      if (!window.MirrorStorageV2 || typeof window.MirrorStorageV2.addCompositeToAlbum !== "function") {
        console.error("storage-place.js: window.MirrorStorageV2 が見つかりません。");
        return;
      }
      btn.disabled = true;
      if (!(await confirmAlbumAdd(selected.id))) {
        btn.disabled = false;
        return;
      }
      try {
        const result = await window.MirrorStorageV2.addCompositeToAlbum(selected.id);
        alert(result.already ? "この写真はすでにアルバムに登録されています。" : "アルバムに登録しました。");
      } catch (e) {
        console.error("storage-place.js: アルバムへの登録に失敗しました:", e);
        alert(e && e.code === "ALBUM_FULL"
          ? "アルバムがいっぱいです（" + window.MirrorStorageV2.ALBUM_FREE_LIMIT + "枚まで）。"
          : "アルバムに登録できませんでした。もう一度お試しください。");
      }
      btn.disabled = false;
    });

    return btn;
  }

  function renderAlbumAddButton() {
    const btn = ensureAlbumAddButton();
    if (!btn) return;
    const selected = state.items.find((i) => i.id === state.selectedId);
    btn.style.display =
      !state.pickMode && state.category === "composed" && selected && selected.type === "composite"
        ? "inline-block"
        : "none";
  }

  function renderCategoryTabs() {
    const tabs = document.querySelectorAll("#storageCategoryTabs .categoryTabBtn");
    tabs.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.category === state.category);
    });
  }

  // 「＋ 人物を追加」「＋ 服・素材を追加」は、素材タブを見ているときだけ出す
  // （合成済み・アルバムはユーザーが手動で追加するものではないため）。
  // 合成アプリから「選ぶ」目的で開かれている場合は、選ぼうとしている種類の
  // ボタンだけを出す（人物を選ぶとき＝人物を追加、服を選ぶとき＝服・素材を追加）。
  // 追加した画像は、その場でそのまま選べる。
  function renderAddButton() {
    const show = (id, type) => {
      const btn = document.getElementById(id);
      if (!btn) return;
      const relevantForPick = !state.pickMode || state.imageType === type;
      // スマホ用の画面では、見ている方（人物 / 服・素材）の追加ボタンだけを出す
      const relevantForSwitch = !IS_MOBILE_PAGE || state.pickMode || state.materialType === type;
      btn.style.display = state.category === "material" && relevantForPick && relevantForSwitch ? "inline-block" : "none";
    };
    show("personAddBtn", "person");
    show("clothesAddBtn", "outfit");
  }

  function renderConfirmButton() {
    const btn = document.getElementById("lunaConfirmPickBtn");
    if (!btn) return;

    if (!state.pickMode) {
      btn.style.display = "none";
      return;
    }

    btn.style.display = "block";
    btn.disabled = !state.selectedId;
  }

  /* ---------------- スマホ用の画面だけの表示 ---------------- */

  // 「素材」の中の 人物 / 服・素材 の切り替え（素材タブで、選ぶ目的で開かれていないときだけ出す）
  function renderMaterialSwitch() {
    const wrap = document.getElementById("materialTypeSwitch");
    if (!wrap) return;
    wrap.hidden = !(state.category === "material" && !state.pickMode);
    wrap.querySelectorAll(".materialTypeBtn").forEach((btn) => {
      const on = btn.dataset.type === state.materialType;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  // 「人物の写真　7枚」などの枚数（自分の画像と共通の画像を合わせた、並んでいる枚数）
  function renderCountLabel() {
    const label = document.getElementById("storageCountLabel");
    if (!label) return;
    const n = visibleItems().length;
    let name;
    if (state.category === "composed") name = "合成済みの写真";
    else if (state.category === "album") name = "アルバムの写真";
    else {
      const type = state.pickMode ? state.imageType : state.materialType;
      name = type === "person" ? "人物の写真" : "服・素材の写真";
    }
    label.textContent = name + "　" + n + "枚";
  }

  // 選択中のときだけ、削除・アルバムに登録の並ぶ行を出す
  function renderMobileActions() {
    const pager = document.getElementById("ClothesPager");
    if (!pager) return;
    const del = document.getElementById("lunaDeleteBtn");
    const album = document.getElementById("lunaAlbumAddBtn");
    const hasDelete = !!(del && del.style.visibility === "visible");
    const hasAlbum = !!(album && album.style.display !== "none");
    pager.hidden = !(hasDelete || hasAlbum);
  }

  function renderMobile() {
    if (!IS_MOBILE_PAGE) return;
    renderMaterialSwitch();
    renderCountLabel();
    renderMobileActions();
  }

  function render() {
    renderCategoryTabs();
    renderAddButton();
    renderSlots();
    renderPager();
    renderDeleteButton();
    renderAlbumAddButton();
    renderConfirmButton();
    renderMobile();
  }

  /* ---------------- データ取得 ---------------- */

  // 管理者が登録した、全ユーザー共通の画像を取得する。
  // サーバー(/api/shared-images)がCloudinary上の一覧をそのつど返す。
  // 失敗しても致命的ではないので、空配列を返して通常の一覧表示は続ける。
  async function loadSharedImages() {
    try {
      const res = await fetch("/api/shared-images");
      if (!res.ok) return [];
      const data = await res.json();
      const images = Array.isArray(data.images) ? data.images : [];
      return images
        // 管理者が「人物」か「服」を付けた画像だけ。種類が分からないものは出さない
        .filter((img) => img && (img.type === "person" || img.type === "outfit"))
        .map((img) => ({
          id: img.id,
          dataUrl: img.dataUrl,
          type: img.type, // "person"（人物）か "outfit"（服）。サーバーが管理者の登録時の種類を返す
          label: "共通素材",
          isShared: true // 本人の画像と区別する印（消せない等の制御に使う）
        }));
    } catch (e) {
      console.error("storage-place.js: 共通画像の取得に失敗しました:", e);
      return [];
    }
  }

  async function loadClothes() {
    if (!window.MirrorStorageV2 || typeof window.MirrorStorageV2.list !== "function") {
      console.error(
        "storage-place.js: window.MirrorStorageV2 が見つかりません。" +
        "mirror-storage-v2.js が正しく読み込まれているか確認してください。"
      );
      return;
    }

    // 合成アプリ等からの「画像を選ぶ」呼び出し（target付き）のときは、
    // 従来通り type（服 or 人物）でも絞り込む。それ以外は
    // カテゴリタブだけで絞り込む（素材＝人物・服まとめて表示）。
    const categoryDef = CATEGORY_DEFS[state.category] || { types: [] };
    let types = categoryDef.types;
    if (state.pickMode) types = types.filter((t) => t === state.imageType);

    try {
      // V2 の list() は type を1つずつしか絞り込めないため、種類ごとに取得してまとめる
      const lists = await Promise.all(
        types.map((type) => window.MirrorStorageV2.list({ type }))
      );
      let items = [].concat(...lists);
      items.sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));

      // 「素材」タブを見ているときは、通常画面と同じく、管理者が登録した
      // 全ユーザー共通の画像も一緒に表示する（合成画面から開いた場合も同様）
      if (state.category === "material") {
        let sharedItems = await loadSharedImages();
        // 画像を選ぶために開かれたとき（人物を選ぶ／服を選ぶ）は、その種類だけにする
        if (state.pickMode) sharedItems = sharedItems.filter((i) => i.type === state.imageType);
        items = items.concat(sharedItems);
      }

      state.items = items;
    } catch (e) {
      console.error("storage-place.js: 画像の取得に失敗しました:", e);
      state.items = [];
    }

    // 選んでいた画像が、更新後の一覧から消えていたら選択解除
    if (state.selectedId && !state.items.some((i) => i.id === state.selectedId)) {
      state.selectedId = null;
    }

    clampPage();
    render();
  }

  /* ---------------- 共通画像を、本人のV2へ取り込む ---------------- */

  // 管理者の共通画像（Cloudinary）は、本人のV2には入っていない。
  // 合成へ渡すときだけ、その人のV2へ person / outfit として取り込み、
  // V2の画像IDで渡す（取り込み済みなら、同じ画像を二重に作らず前のIDを使う）。
  const IMPORTED_KEY = "lunaSharedImportedV2";

  function readImportedMap() {
    try {
      return JSON.parse(window.localStorage.getItem(IMPORTED_KEY) || "{}") || {};
    } catch (e) {
      return {};
    }
  }

  function writeImportedMap(map) {
    try {
      window.localStorage.setItem(IMPORTED_KEY, JSON.stringify(map));
    } catch (e) {
      /* 覚えておけなくても、取り込み自体は成功しているので続ける */
    }
  }

  async function importSharedToV2(item) {
    const V2 = window.MirrorStorageV2;
    if (!V2 || typeof V2.registerPerson !== "function" || typeof V2.registerOutfit !== "function") {
      throw new Error("window.MirrorStorageV2 が見つかりません");
    }
    if (item.type !== "person" && item.type !== "outfit") {
      throw new Error("共通画像の種類が分かりません");
    }

    // 取り込み済み：V2にまだあり、種類も同じなら、そのIDを使う
    const imported = readImportedMap();
    const mapKey = item.type + ":" + item.id;
    if (imported[mapKey]) {
      const existing = await V2.get(imported[mapKey]);
      if (existing && existing.type === item.type) return existing.id;
    }

    const res = await fetch(item.dataUrl);
    if (!res.ok) throw new Error("共通画像を読み込めませんでした");
    const blob = await res.blob();
    const dataUrl = await readFileAsDataUrl(blob);

    const saved =
      item.type === "person" ? await V2.registerPerson(dataUrl) : await V2.registerOutfit(dataUrl);

    imported[mapKey] = saved.id;
    writeImportedMap(imported);
    return saved.id;
  }

  /* ---------------- 操作 ---------------- */

  function bindEvents() {
    const collection = document.getElementById("ClothesCollection");
    if (collection) {
      collection.addEventListener("click", (e) => {
        const slot = e.target.closest(".storageSlot");
        if (!slot || !collection.contains(slot)) return;
        if (!slot.classList.contains("filled")) return; // 空の枠は何もしない

        const id = slot.dataset.imageId;
        state.selectedId = state.selectedId === id ? null : id;
        renderSlots();
        renderDeleteButton();
        renderAlbumAddButton();
        renderConfirmButton();
        renderMobile();
      });
    }

    // ページ切り替え（◀ / ▶）。見えていない画像を選んだまま削除・確定しないよう、
    // ページを変えたら選択は解除する
    function changePage(delta) {
      const next = currentPage() + delta;
      if (next < 0 || next > totalPages() - 1) return;
      state.pageByCategory[state.category] = next;
      state.selectedId = null;
      render();
    }
    const prevBtn = document.getElementById("clothesPrevBtn");
    const nextBtn = document.getElementById("clothesNextBtn");
    if (prevBtn) prevBtn.addEventListener("click", () => changePage(-1));
    if (nextBtn) nextBtn.addEventListener("click", () => changePage(1));

    // 「削除」：選択中の画像を、確認のうえ MirrorStorageV2 から削除する
    const deleteBtn = document.getElementById("lunaDeleteBtn");
    if (deleteBtn) {
      deleteBtn.addEventListener("click", async () => {
        const selected = state.items.find((i) => i.id === state.selectedId);
        if (!selected || selected.isShared) return;
        if (!window.confirm("選択中の画像を削除しますか？\n削除すると元に戻せません。")) return; // キャンセル時は何もしない

        if (!window.MirrorStorageV2 || typeof window.MirrorStorageV2.remove !== "function") {
          console.error("storage-place.js: window.MirrorStorageV2 が見つかりません。");
          return;
        }

        deleteBtn.disabled = true;
        try {
          const removed = await window.MirrorStorageV2.remove(selected.id);
          if (removed) {
            state.selectedId = null;
            await loadClothes(); // 一覧・ページ数を更新（最後のページが空になったら前のページへ）
          } else {
            console.error("storage-place.js: 画像を削除できませんでした（見つからないか、他ユーザーの画像です）:", selected.id);
          }
        } catch (e) {
          console.error("storage-place.js: 画像の削除に失敗しました:", e);
        }
        deleteBtn.disabled = false;
      });
    }

    // ストレージ切替タブ（素材 / 合成済み / アルバム）
    const tabsWrap = document.getElementById("storageCategoryTabs");
    if (tabsWrap) {
      tabsWrap.addEventListener("click", (e) => {
        const btn = e.target.closest(".categoryTabBtn");
        if (!btn || !tabsWrap.contains(btn)) return;

        const category = btn.dataset.category;
        if (!category || category === state.category || !CATEGORY_DEFS[category]) return;

        state.category = category;
        state.selectedId = null; // カテゴリが変わったら選択状態はリセットする
        loadClothes();
      });
    }

    const confirmBtn = document.getElementById("lunaConfirmPickBtn");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", async () => {
        if (!state.selectedId || !state.returnUrl) return;
        const sep = state.returnUrl.includes("?") ? "&" : "?";

        // アルバムへ登録する選択は、戻る前にここで確認する（選んだ写真が見えているうちに）
        if (state.target === "album") {
          confirmBtn.disabled = true;
          const ok = await confirmAlbumAdd(state.selectedId);
          confirmBtn.disabled = false;
          if (!ok) return;
        }

        // 共通画像(Cloudinary)を選んだときは、本人のV2へ person / outfit として取り込み、
        // 戻り先へは V2 の画像IDだけを渡す（URLは渡さない）
        let imageId = state.selectedId;
        const selectedItem = state.items.find((i) => i.id === state.selectedId);
        if (selectedItem && selectedItem.isShared) {
          // 選んでいる場所と種類が違う画像は渡さない（人物の場所に服、服の場所に人物）
          if (selectedItem.type !== state.imageType) {
            alert("この場所では選べない種類の画像です。");
            return;
          }
          confirmBtn.disabled = true;
          try {
            imageId = await importSharedToV2(selectedItem);
            confirmBtn.disabled = false; // 戻るボタンで戻ってきても押せるようにしておく
          } catch (e) {
            console.error("storage-place.js: 共通画像を取り込めませんでした:", e);
            alert(e && e.code === "LIMIT_REACHED"
              ? e.message
              : "画像を取り込めませんでした。もう一度お試しください。");
            confirmBtn.disabled = false;
            return;
          }
        }

        window.location.href =
          state.returnUrl + sep + "imageId=" + encodeURIComponent(imageId) +
          "&target=" + encodeURIComponent(state.target);
      });
    }

    // 「＋ 人物を追加」「＋ 服・素材を追加」：素材タブでのみ表示。選んだ画像を、
    // 押したボタンの種類（人物＝type:"person" / 服＝type:"outfit"）で、
    // ログイン中ユーザーの MirrorStorageV2 へ保存する
    setupAddButton("personAddBtn", "personAddInput", "registerPerson");
    setupAddButton("clothesAddBtn", "clothesAddInput", "registerOutfit");
  }

  function setupAddButton(btnId, inputId, registerName) {
    const addBtn = document.getElementById(btnId);
    const addInput = document.getElementById(inputId);
    if (addBtn && addInput) {
      addBtn.addEventListener("click", () => {
        if (addBtn.disabled) return;
        addInput.click();
      });

      addInput.addEventListener("change", async () => {
        const file = addInput.files && addInput.files[0];
        if (!file) return;

        if (!window.MirrorStorageV2 || typeof window.MirrorStorageV2[registerName] !== "function") {
          console.error("storage-place.js: window.MirrorStorageV2 が見つかりません。");
          addInput.value = "";
          return;
        }

        addBtn.disabled = true;
        const originalLabel = addBtn.textContent;
        addBtn.textContent = "追加中…";

        try {
          const dataUrl = await readFileAsDataUrl(file);
          const saved = await window.MirrorStorageV2[registerName](dataUrl);
          state.selectedId = saved.id; // 追加した画像をそのまま選択状態にする
          await loadClothes();
          goToPageOf(saved.id); // 追加した画像が載っているページを表示する
          render();
          scrollToSlot(saved.id); // スマホ用の画面：追加した画像の位置まで見せる
        } catch (e) {
          console.error("storage-place.js: 画像の追加に失敗しました:", e);
          // 保存枚数の上限に達しているときは、その理由を伝える（今ある画像は消さない）
          if (e && e.code === "LIMIT_REACHED") alert(e.message);
        }

        addBtn.disabled = false;
        addBtn.textContent = originalLabel;
        addInput.value = ""; // 同じファイルを連続で選べるようにリセット
      });
    }
  }

  // スマホ用の画面：指定した画像の枠が見える位置までずらす（PCでは何もしない）
  function scrollToSlot(id) {
    if (!IS_MOBILE_PAGE || !id) return;
    const slots = document.querySelectorAll("#ClothesCollection .storageSlot");
    for (const slot of slots) {
      if (slot.dataset.imageId === id) {
        try { slot.scrollIntoView({ block: "nearest" }); } catch (e) { /* 古いブラウザでは何もしない */ }
        return;
      }
    }
  }

  // スマホ用の画面だけの操作：人物 / 服・素材 の切り替えと、「案内」の画面の開閉
  function bindMobileEvents() {
    if (!IS_MOBILE_PAGE) return;

    const sw = document.getElementById("materialTypeSwitch");
    if (sw) {
      sw.addEventListener("click", (e) => {
        const btn = e.target.closest(".materialTypeBtn");
        if (!btn || !sw.contains(btn)) return;
        const type = btn.dataset.type;
        if ((type !== "person" && type !== "outfit") || type === state.materialType) return;
        state.materialType = type;
        state.selectedId = null; // 見ている種類が変わったら選択は解除する
        render();
        const collection = document.getElementById("ClothesCollection");
        if (collection) collection.scrollTop = 0;
      });
    }

  }

  // 「案内」の開け閉め（PC用・スマホ用で共通。中身は templates/_luna_guide.html）
  // もとはスマホ用の画面だけで動いていた（bindMobileEvents の中）。PC用にも「案内」を付けたので、ここに切り出した
  function bindGuide() {
    const guide = document.getElementById("lunaGuide");
    const openBtn = document.getElementById("lunaGuideOpenBtn");
    const closeBtn = document.getElementById("lunaGuideCloseBtn");
    if (!guide || !openBtn) return;
    const openGuide = () => {
      guide.hidden = false;
      if (closeBtn) closeBtn.focus();
    };
    const closeGuide = () => {
      if (guide.hidden) return;
      guide.hidden = true;
      openBtn.focus();
    };
    openBtn.addEventListener("click", openGuide);
    if (closeBtn) closeBtn.addEventListener("click", closeGuide);
    // 暗くなっている所（案内の外）を押したとき、Esc キーでも閉じる
    guide.addEventListener("click", (e) => {
      if (e.target === guide) closeGuide();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeGuide();
    });
    // 戻るボタンでこの画面に戻ったとき、案内が開いたままにならないようにする
    window.addEventListener("pageshow", () => {
      guide.hidden = true;
    });
  }

  // 選んだファイルを dataUrl（base64）に変換する
  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  /* ---------------- 旧ストレージ（MirrorDB）からの移行 ---------------- */

  // 旧ストレージの画像は、保存されている type（person / clothing）だけを根拠に V2 へ移す。
  //   person → person（人物） / clothing → outfit（服）
  // 画像の見た目での推測はしない。持ち主が今のログイン会員と確認できないもの、
  // type がどちらでもないものは移さず、コンソールに件数を出す。
  // 旧データは削除しない。移した画像は固定ID（legacy_会員_旧ID）なので、何度動かしても二重にならない。
  const LEGACY_TYPE_MAP = { person: "person", clothing: "outfit" };

  function readLegacyImages() {
    return new Promise((resolve) => {
      if (!window.indexedDB) return resolve(null);
      let req;
      try {
        req = window.indexedDB.open("MirrorDB");
      } catch (e) {
        return resolve(null);
      }
      // 旧DBが無いときに空のDBを作ってしまわないよう、新規作成になったら中止する
      req.onupgradeneeded = () => {
        try { req.transaction.abort(); } catch (e) { /* 無視 */ }
      };
      req.onerror = () => resolve(null);
      req.onsuccess = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains("images")) {
          db.close();
          return resolve(null);
        }
        const getAll = db.transaction("images", "readonly").objectStore("images").getAll();
        getAll.onsuccess = () => { db.close(); resolve(getAll.result || []); };
        getAll.onerror = () => { db.close(); resolve(null); };
      };
    });
  }

  async function migrateLegacyImages() {
    const V2 = window.MirrorStorageV2;
    if (!V2 || typeof V2.registerPerson !== "function" || typeof V2.registerOutfit !== "function") return;

    let ownerKey = null;
    try {
      const res = await fetch("/api/storage-owner", { credentials: "same-origin", headers: { Accept: "application/json" } });
      const data = res.ok ? await res.json() : null;
      ownerKey = data && data.ownerKey ? String(data.ownerKey) : null;
    } catch (e) {
      return;
    }
    if (!ownerKey) return;

    const doneKey = "legacyMigratedV2:" + ownerKey;
    try {
      if (window.localStorage.getItem(doneKey) === "1") return;
    } catch (e) { /* 覚えられなくても、IDが固定なので二重にはならない */ }

    const legacy = await readLegacyImages();
    if (!legacy || legacy.length === 0) return;

    const idPart = ownerKey.replace(/[^A-Za-z0-9]/g, "_");
    const result = { moved: 0, already: 0, noOwner: [], unknownType: [], noImage: [], failed: [] };

    for (const item of legacy) {
      if (!item || !item.id) continue;
      if (!item.ownerKey) { result.noOwner.push(item.id); continue; }
      if (item.ownerKey !== ownerKey) continue; // 他の会員の画像には触れない
      const kind = LEGACY_TYPE_MAP[item.type];
      if (!kind) { result.unknownType.push(item.id); continue; }
      if (typeof item.dataUrl !== "string" || !item.dataUrl) { result.noImage.push(item.id); continue; }

      const newId = "legacy_" + idPart + "_" + item.id;
      try {
        if (await V2.get(newId)) { result.already++; continue; }
        const extra = { id: newId };
        if (item.createdAt) extra.createdAt = item.createdAt;
        if (item.label) extra.label = item.label;
        if (kind === "person") await V2.registerPerson(item.dataUrl, extra);
        else await V2.registerOutfit(item.dataUrl, extra);
        result.moved++;
      } catch (e) {
        result.failed.push(item.id);
      }
    }

    console.info("storage-place.js: 旧ストレージからの移行", result);
    if (result.failed.length === 0) {
      try { window.localStorage.setItem(doneKey, "1"); } catch (e) { /* 無視 */ }
    }
  }

  /* ---------------- 他アプリ連携用の窓口（今回は最小限） ----------------
   * 今回は合成アプリ等への送信処理までは作り込まないが、
   * 将来つなぎやすいように、選択中の画像を取得する口だけ用意しておく。
   * ------------------------------------------------------------------- */
  window.LunaStorage = {
    getSelectedImage() {
      return state.items.find((i) => i.id === state.selectedId) || null;
    },
    refresh: loadClothes
  };

  function init() {
    bindEvents();
    bindMobileEvents();
    bindGuide();
    // 旧ストレージの画像を先に V2 へ移してから、一覧を出す（失敗しても一覧は出す）
    migrateLegacyImages().catch((e) => console.error("storage-place.js: 旧画像の移行に失敗しました:", e)).then(loadClothes);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
