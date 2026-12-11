/*
 * shop.js
 * ------------------------------------------------------------
 * 無料ショップ「LUMIÈRE by ミラー」の画面の動き。
 *
 * 商品データ（第2段階）
 *   管理者が登録して「公開」にした商品だけを、サーバー（/api/shop/items）から取得して表示する。
 *   売り場（系統）の名前・順番・商品は、すべて管理者の登録内容。
 *   公開の商品が1つも無いときは「準備中」、取得できないときは「読み込めませんでした」を表示する。
 *   確認用：アドレスの最後に ?sample=1 を付けると、shop-data.js の仮データ（6売り場×3着）で
 *           デザインだけを確認できる（サーバーのデータは使わない）。
 *   看板（店名・キャッチコピー）と背景画像は、shop-data.js の設定を使う。
 *
 * 今回できること（第1段階から変更なし）
 *   ・売り場（系統）の切り替え
 *   ・売り場ごとの商品を、左右の矢印（スワイプ・キーボードの左右キーも）で切り替え
 *   ・商品名・種類・現在位置のドット表示
 *   ・「ミラーで試着」「バッグ」は無料Web版では使わないため、shop.html で見えなくしている
 *     （有料アプリ版で使う予定なので、ボタンと「準備中」の処理は残してある）
 *   ・「無料で受け取る」→ 表示中の服の画像を、ルナのストレージの「服」に保存する（onReceive）
 *     保存は既存の MirrorStorageV2.registerOutfit を使う（服の上限50枚もそこで判定される）
 *
 * 後から足す機能のための差し込み口
 *   ・getCurrent()    : いま表示中の売り場と商品を返す（商品IDや価格も入っている）。
 *                       「ミラーで試着」「無料で受け取る」の接続時に使う。
 *   ・画面の部品には data-soon が付いている。接続するときは、その属性を外して、
 *                       onSoon() の代わりに本物の処理を呼ぶ。
 */
(function () {
  "use strict";

  var KIND_LABEL = { normal: "普通の服", cosplay: "コスプレ風" };
  var SWIPE_MIN_PX = 45;

  var $ = function (id) { return document.getElementById(id); };

  var els = {
    bg: $("shopBg"),
    scene: $("shopBgScene"),
    name: $("shopName"),
    sub: $("shopSub"),
    tagline: $("shopTagline"),
    tabsWrap: $("floorTabs").parentNode,
    tabs: $("floorTabs"),
    prev: $("prevBtn"),
    next: $("nextBtn"),
    showcase: $("showcase"),
    inner: $("showcaseInner"),
    kindTag: $("kindTag"),
    kindText: $("kindText"),
    slot: $("itemSlot"),
    placeholder: $("itemPlaceholder"),
    image: $("itemImage"),
    itemName: $("itemName"),
    itemSpec: $("itemSpec"),
    dots: $("dots"),
    toast: $("toast")
  };

  var config = window.MIRROR_SHOP_DATA || {}; // 看板・背景・（確認用の）仮データ
  var data = null;                            // 表示中のデータ（{floors: [...]}）。読み込み後に入る
  var state = { floor: 0, item: 0 };
  var toastTimer = null;
  var photoLayers = [];                       // 背景写真の層（左・正面・右）

  // ---- いま表示しているもの（将来の機能接続用）----
  function getCurrent() {
    if (!data || !data.floors || !data.floors.length) return null;
    var floor = data.floors[state.floor];
    return { floor: floor, item: floor.items[state.item] };
  }
  window.MirrorShop = { getCurrent: getCurrent };

  // ---- データの取得 ----
  function loadShopData() {
    var wantSample = /(?:^|[?&])sample=1(?:&|$)/.test(window.location.search);
    if (wantSample) {
      return Promise.resolve({ floors: config.floors || [] });
    }
    var url = document.body.getAttribute("data-items-url");
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" }, cache: "no-store" })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (json) {
        return { floors: Array.isArray(json.floors) ? json.floors : [] };
      });
  }

  // ---- 「準備中」の表示 ----
  function showToast(text, ms) {
    els.toast.textContent = text;
    els.toast.classList.add("isShown");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      els.toast.classList.remove("isShown");
    }, ms || 1600);
  }

  function onSoon() {
    showToast("準備中");
  }

  // ---- 「無料で受け取る」：表示中の服を、ルナのストレージの「服」に保存する ----
  // 画像はそのままの形式で保存する（共有画像の取り込みと同じく、読み込んで dataURL にするだけ）
  function blobToDataUrl(blob) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(reader.result); };
      reader.onerror = function () { reject(reader.error); };
      reader.readAsDataURL(blob);
    });
  }

  var receiving = false;

  function onReceive() {
    if (receiving) return; // 続けて押しても、1回だけ保存する
    var cur = getCurrent();
    var storage = window.MirrorStorageV2;
    if (!cur || !cur.item || !cur.item.image) {
      showToast("この服は、まだ受け取れません");
      return;
    }
    if (!storage || typeof storage.registerOutfit !== "function") {
      showToast("保存できませんでした");
      return;
    }
    var item = cur.item;
    var btn = $("receiveBtn");
    receiving = true;
    if (btn) btn.disabled = true;

    fetch(item.image, { mode: "cors", credentials: "omit" })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.blob();
      })
      .then(blobToDataUrl)
      .then(function (dataUrl) {
        var extra = item.name ? { label: item.name } : undefined;
        return storage.registerOutfit(dataUrl, extra);
      })
      .then(function () {
        showToast("受け取りました（ストレージの「服」）", 2600);
      })
      .catch(function (e) {
        if (e && e.code === "LIMIT_REACHED") {
          // 服の上限（50枚）：ほかの画面と同じ案内を出す（今ある画像は消さない）
          alert(e.message);
        } else {
          console.error("shop.js: 受け取りに失敗しました:", e);
          showToast("受け取れませんでした。もう一度お試しください", 2600);
        }
      })
      .then(function () {
        receiving = false;
        if (btn) btn.disabled = false;
      });
  }

  // ---- 看板 ----
  function renderBoard() {
    if (config.shopName) els.name.textContent = config.shopName;
    if (config.shopSub) els.sub.textContent = config.shopSub;
    if (config.tagline) els.tagline.textContent = config.tagline;

    // 背景写真：左・正面・右の3枚があれば入れ替えて使い、無ければ1枚、それも無ければCSSで描いた店内のまま
    var set = config.backgroundImages || {};
    var urls = [set.left, set.front || config.backgroundImage, set.right];
    var hasThree = !!(set.left && set.front && set.right);
    if (!hasThree) {
      urls = config.backgroundImage ? [config.backgroundImage] : [];
    }
    urls.forEach(function (url) {
      var layer = document.createElement("div");
      layer.className = "shopBgPhoto";
      layer.style.backgroundImage = "url(\"" + String(url).replace(/"/g, "%22") + "\")";
      els.scene.appendChild(layer);
      photoLayers.push(layer);
    });
    if (photoLayers.length) {
      els.bg.classList.add("hasPhoto");
      showPhoto(0.5);
    }
  }

  // pan（0=最初の商品〜1=最後の商品）に合わせて、見せる写真を選ぶ
  function showPhoto(pan) {
    if (!photoLayers.length) return;
    var index = photoLayers.length === 3 ? (pan < 1 / 3 ? 0 : (pan < 2 / 3 ? 1 : 2)) : 0;
    for (var i = 0; i < photoLayers.length; i++) {
      photoLayers[i].classList.toggle("isActive", i === index);
    }
  }

  // ---- 商品が無い・読み込めないときの表示 ----
  function showMessage(title, sub) {
    data = null;
    els.tabs.textContent = "";
    els.tabsWrap.hidden = true;
    els.dots.textContent = "";
    els.kindTag.hidden = true;
    els.itemName.textContent = title;
    els.itemSpec.textContent = sub || "";
    els.image.onerror = null;
    els.image.removeAttribute("src");
    els.image.hidden = true;
    els.placeholder.hidden = false;
    els.slot.classList.remove("hasImage");
    els.prev.disabled = true;
    els.next.disabled = true;
  }

  // ---- 売り場の切り替え ----
  function pad2(n) {
    return (n < 10 ? "0" : "") + n;
  }

  function renderTabs() {
    els.tabs.textContent = "";
    els.tabsWrap.hidden = false;
    data.floors.forEach(function (floor, index) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "floorTab";
      btn.setAttribute("role", "tab");
      btn.setAttribute("data-index", String(index));
      btn.textContent = "フロア " + pad2(index + 1) + " : " + floor.name;
      btn.addEventListener("click", function () {
        selectFloor(index);
      });
      els.tabs.appendChild(btn);
    });
  }

  function updateTabs() {
    var tabs = els.tabs.children;
    for (var i = 0; i < tabs.length; i++) {
      var selected = i === state.floor;
      tabs[i].setAttribute("aria-selected", selected ? "true" : "false");
      tabs[i].tabIndex = selected ? 0 : -1;
    }
    // 選んだ売り場が、横スクロールの中央に来るようにする（ページ全体は動かさない）
    var active = tabs[state.floor];
    if (active) {
      var target = active.offsetLeft - (els.tabs.clientWidth - active.offsetWidth) / 2;
      if (typeof els.tabs.scrollTo === "function") {
        els.tabs.scrollTo({ left: Math.max(0, target), behavior: "smooth" });
      } else {
        els.tabs.scrollLeft = Math.max(0, target);
      }
    }
  }

  // ---- 商品 ----
  function renderDots() {
    var floor = data.floors[state.floor];
    els.dots.textContent = "";
    floor.items.forEach(function (item, index) {
      var dot = document.createElement("button");
      dot.type = "button";
      dot.className = "dot";
      dot.setAttribute("aria-label", (index + 1) + "着目を表示");
      dot.addEventListener("click", function () {
        goToItem(index);
      });
      els.dots.appendChild(dot);
    });
  }

  function updateDots() {
    var dots = els.dots.children;
    for (var i = 0; i < dots.length; i++) {
      var active = i === state.item;
      dots[i].classList.toggle("isActive", active);
      if (active) {
        dots[i].setAttribute("aria-current", "true");
      } else {
        dots[i].removeAttribute("aria-current");
      }
    }
  }

  // 背景を、商品の位置に合わせてずらす（最初の商品＝左寄り、真ん中＝中央、最後＝右寄り）
  function updateBackgroundPan() {
    var count = data.floors[state.floor].items.length;
    var pan = count > 1 ? state.item / (count - 1) : 0.5;
    els.bg.style.setProperty("--pan", String(pan));
    showPhoto(pan);
  }

  function renderItem(direction) {
    var cur = getCurrent();
    if (!cur) return;
    var item = cur.item;

    els.itemName.textContent = item.name || "";
    els.itemSpec.textContent = item.spec || "";

    var isCosplay = item.kind === "cosplay";
    els.kindTag.hidden = false;
    els.kindText.textContent = KIND_LABEL[item.kind] || KIND_LABEL.normal;
    els.kindTag.classList.toggle("isCosplay", isCosplay);

    // 商品画像：あれば表示、無ければ、ハンガーの印
    if (item.image) {
      els.image.onerror = function () {
        // 画像が読み込めなかったときは、印に戻す
        els.image.hidden = true;
        els.placeholder.hidden = false;
        els.slot.classList.remove("hasImage");
      };
      els.image.src = item.image;
      els.image.alt = item.name || "";
      els.image.hidden = false;
      els.placeholder.hidden = true;
      els.slot.classList.add("hasImage");
    } else {
      els.image.onerror = null;
      els.image.removeAttribute("src");
      els.image.hidden = true;
      els.placeholder.hidden = false;
      els.slot.classList.remove("hasImage");
    }

    updateDots();
    updateBackgroundPan();

    // 切り替えの動き（左右どちらから入るか）
    els.inner.classList.remove("swapFromRight", "swapFromLeft");
    if (direction) {
      void els.inner.offsetWidth; // 動きをやり直すための再描画
      els.inner.classList.add(direction > 0 ? "swapFromRight" : "swapFromLeft");
    }
  }

  function selectFloor(index) {
    if (!data) return;
    if (index === state.floor && els.dots.children.length) return;
    state.floor = index;
    state.item = 0;
    updateTabs();
    renderDots();
    renderItem(0);
  }

  function goToItem(index) {
    if (!data) return;
    var count = data.floors[state.floor].items.length;
    if (!count || index === state.item) return;
    var direction = index > state.item ? 1 : -1;
    state.item = index;
    renderItem(direction);
  }

  // 矢印：端まで行ったら、反対側の端に戻る（循環して見られる）
  function step(delta) {
    if (!data) return;
    var count = data.floors[state.floor].items.length;
    if (count < 2) return;
    state.item = (state.item + delta + count) % count;
    renderItem(delta);
  }

  // ---- 操作の取り付け（データを読み込む前に押されても、何も起きないようにしてある）----
  function bindEvents() {
    els.prev.addEventListener("click", function () { step(-1); });
    els.next.addEventListener("click", function () { step(1); });

    // 「無料で受け取る」
    var receiveBtn = $("receiveBtn");
    if (receiveBtn) receiveBtn.addEventListener("click", onReceive);

    // 「準備中」のボタン
    var soonButtons = document.querySelectorAll("[data-soon]");
    for (var i = 0; i < soonButtons.length; i++) {
      soonButtons[i].addEventListener("click", onSoon);
    }

    // キーボードの左右キー（PCでの確認用）
    document.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { step(-1); }
      else if (e.key === "ArrowRight") { step(1); }
    });

    // 展示ケースを、指で左右にはらって切り替える（縦のスクロールは邪魔しない）
    var startX = 0, startY = 0, tracking = false;
    els.showcase.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      tracking = true;
      startX = e.clientX;
      startY = e.clientY;
    });
    els.showcase.addEventListener("pointerup", function (e) {
      if (!tracking) return;
      tracking = false;
      var dx = e.clientX - startX;
      var dy = e.clientY - startY;
      if (Math.abs(dx) >= SWIPE_MIN_PX && Math.abs(dx) > Math.abs(dy) * 1.5) {
        step(dx < 0 ? 1 : -1);
      }
    });
    els.showcase.addEventListener("pointercancel", function () { tracking = false; });
  }

  // ---- 起動 ----
  function start(loaded) {
    if (!loaded.floors.length) {
      showMessage("ただいま準備中です", "商品は、もうすぐ公開されます");
      return;
    }
    data = loaded;
    state.floor = 0;
    state.item = 0;
    els.prev.disabled = false;
    els.next.disabled = false;
    renderTabs();
    updateTabs();
    renderDots();
    renderItem(0);
  }

  renderBoard();
  bindEvents();
  els.prev.disabled = true;
  els.next.disabled = true;

  loadShopData().then(start).catch(function () {
    showMessage("商品を読み込めませんでした", "しばらくしてから、もう一度お試しください");
  });
})();
