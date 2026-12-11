/* =====================================================================
   dressup-effect.js ― DressUp の視覚演出だけを担当するファイル

   流れ：
     合成画面で DressUp を押す → 光が画面を覆う → （光が最大のときに）既存のDressUp処理でミラールームへ移動
     → ミラールーム側も最初から光で覆っておく → 完成画像が鏡に入る（既存の "mirror-dressup" 通知）
     → 光がゆっくり消える → 鏡の中と周りに、最初の約1秒の小さなキラキラ
     → そのあとは、CLOSE（閉じる）を押すまで、控えめなキラキラを少しずつ出し続ける

   このファイルは、既存の処理（Save・MirrorStorageV2・DressUpのID受け渡し・鏡への表示・遷移先）を
   一切書き換えない。やっていることは次の3つだけ。
     ・合成画面：DressUpボタンのクリックを一度だけ預かり、光を出してから、同じボタンのクリックをやり直す
       （やり直したクリックは、これまで通りの synthesis.js の処理にそのまま渡る）
     ・遷移の直前に、sessionStorage へ「演出を出す」目印（時刻）を1つだけ書く
     ・ミラールーム：その目印と、既存のDressUp用ID（mirrorRoomDressUpCompositeId）の両方があるときだけ演出する
       （通常の方法でミラールームを開いたときは、目印が無いので何も起きない）

   読み込む場所：
     ・templates/synthesis.html（</body> の直前）
     ・templates/mirror.html ・ templates/mobile-mirror.html は <head> の中
       （<body> が描かれる前に光を出して、移動の瞬間に光が途切れないようにするため）
   画像素材は使わない（CSSとJavaScriptだけ）。スタイルはこのファイルが自分で追加する。
   ===================================================================== */
(function () {
  "use strict";

  var FX_FLAG = "mirrorDressUpFx";                // 演出の目印（遷移の直前に合成画面が書く。値は時刻）
  var DRESSUP_KEY = "mirrorRoomDressUpCompositeId"; // 既存のDressUp用ID（synthesis.js が書く）
  var FLAG_MAX_AGE_MS = 15000;                    // 目印がこれより古いときは無視する

  var LIGHT_IN_MS = 1000;     // 合成画面：光が広がる時間
  var LIGHT_HOLD_MS = 150;    // 光が最大のまま、遷移を始めるまでの間
  var LIGHT_OUT_MS = 900;     // ミラールーム：光が晴れる時間
  var WAIT_IMAGE_MAX_MS = 2500; // 完成画像が来ないときの保険（光だけ消して終わる）
  var SPARKLE_START_RATE = 0.4; // 光が晴れる途中（40%）からキラキラを始める
  var LIGHT_PEAK = 0.97;      // 一瞬でも真っ白にはしない（ほぼ光に包まれた状態）

  var reduceMotion = false;
  try {
    reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  } catch (e) {}

  // ---- スタイル（このファイルだけで完結させる） -------------------------
  function addStyle() {
    if (document.getElementById("dressupFxStyle")) return;
    var css =
      "#dressupFxLight{position:fixed;left:0;top:0;right:0;bottom:0;z-index:2147483000;opacity:0;pointer-events:none;" +
      "background:" +
        "radial-gradient(ellipse at 50% 42%,rgba(255,255,255,.98) 0%,rgba(255,251,253,.93) 36%,rgba(255,238,247,.8) 70%,rgba(255,244,251,.72) 100%)," +
        "linear-gradient(180deg,rgba(255,255,255,.4),rgba(255,236,246,.4));" +
      "will-change:opacity}" +
      ".dressupFxSp{position:fixed;z-index:2147482990;pointer-events:none;opacity:0;" +
      "transform:translate(-50%,-50%) scale(0);animation:dressupFxSp var(--d,700ms) ease-out var(--delay,0ms) forwards}" +
      ".dressupFxSp i{position:absolute;left:0;top:0;right:0;bottom:0;display:block}" +
      ".dressupFxSp .g{border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,1) 0%,rgba(255,222,140,.95) 28%,rgba(255,196,110,.55) 52%,rgba(255,196,110,0) 72%)}" +
      ".dressupFxSp .s{background:linear-gradient(135deg,#fffdf4 15%,#ffd36e 100%);" +
      "clip-path:polygon(50% 0,60% 40%,100% 50%,60% 60%,50% 100%,40% 60%,0 50%,40% 40%)}" +
      "@keyframes dressupFxSp{0%{opacity:0;transform:translate(-50%,-50%) scale(0) rotate(0deg)}" +
      "30%{opacity:1;transform:translate(-50%,-50%) scale(1) rotate(25deg)}" +
      "100%{opacity:0;transform:translate(-50%,-50%) scale(.35) rotate(80deg)}}";
    var style = document.createElement("style");
    style.id = "dressupFxStyle";
    style.appendChild(document.createTextNode(css));
    (document.head || document.documentElement).appendChild(style);
  }

  function makeLight(startOpacity) {
    addStyle();
    var el = document.createElement("div");
    el.id = "dressupFxLight";
    el.setAttribute("aria-hidden", "true");
    el.style.opacity = String(startOpacity);
    return el;
  }

  function removeLight() {
    var el = document.getElementById("dressupFxLight");
    if (el && el.parentNode) el.parentNode.removeChild(el);
  }

  function clearFlag() {
    try { sessionStorage.removeItem(FX_FLAG); } catch (e) {}
  }

  // =====================================================================
  // 合成画面側：DressUpボタンを押したら、光を出してから、これまで通りの処理へ
  // =====================================================================
  var playing = false;
  var bypass = false;

  document.addEventListener("click", function (event) {
    var target = event.target;
    var btn = target && target.closest ? target.closest("#dressUpBtn") : null;
    if (!btn) return;
    if (bypass) return; // 演出のあとにやり直したクリック：既存の処理へそのまま通す

    // 既存の処理を、いったん止める（光のあとで、同じクリックをやり直す）
    event.stopImmediatePropagation();
    event.preventDefault();
    if (playing) return; // 連打は無視
    playing = true;

    var light = makeLight(0);
    light.style.pointerEvents = "auto"; // 光っている間は、他のボタンを押せないようにする
    light.style.transition = "opacity " + LIGHT_IN_MS + "ms cubic-bezier(.35,0,.7,.55)"; // だんだん強くなる
    (document.body || document.documentElement).appendChild(light);
    void light.offsetWidth; // 開始の状態を確定させてから、変化させる
    light.style.opacity = String(LIGHT_PEAK);

    setTimeout(function () {
      // 光が最大のタイミングで、目印を書いて、既存のDressUp処理（ID保存→遷移）を走らせる
      try { sessionStorage.setItem(FX_FLAG, String(Date.now())); } catch (e) {}
      bypass = true;
      try { btn.click(); } finally { bypass = false; }

      // 遷移しなかったとき（IDが無い等）の保険：光と目印を片づけて、元の画面に戻す
      setTimeout(function () {
        clearFlag();
        removeLight();
        playing = false;
      }, 2000);
    }, LIGHT_IN_MS + LIGHT_HOLD_MS);
  }, true);

  // 「戻る」で合成画面に戻ってきたとき（ページが復元されたとき）は、光を残さない
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      removeLight();
      clearFlag();
      playing = false;
    }
  });

  // =====================================================================
  // ミラールーム側：光で覆った状態で始め、完成画像が入ったら光を晴らして、キラキラを出す
  // =====================================================================
  function isMirrorRoomPage() {
    return /\/(mobile-)?mirror\/?$/.test(location.pathname);
  }

  // 目印と、既存のDressUp用IDの両方があるときだけ true（目印は1回で消す）
  function shouldPlayOnArrival() {
    var ok = false;
    try {
      var stamp = Number(sessionStorage.getItem(FX_FLAG));
      sessionStorage.removeItem(FX_FLAG);
      ok = !!stamp && Date.now() - stamp >= 0 && Date.now() - stamp <= FLAG_MAX_AGE_MS &&
           !!sessionStorage.getItem(DRESSUP_KEY);
    } catch (e) {
      ok = false;
    }
    return ok;
  }

  function mirrorRect() {
    var el = document.getElementById("mirrorInner") || document.getElementById("mobile-mirrorInner");
    var r = el ? el.getBoundingClientRect() : null;
    if (r && r.width > 20 && r.height > 20) {
      return { cx: r.left + r.width / 2, cy: r.top + r.height / 2, size: Math.min(r.width, r.height) };
    }
    // 鏡の位置が取れなかったときは、画面の中央付近
    var w = window.innerWidth, h = window.innerHeight;
    return { cx: w / 2, cy: h * 0.45, size: Math.min(w, h) * 0.5 };
  }

  // 鏡の中と周りに、小さな光の粒と星形を出す。
  // 引数なし：最初の1秒ほどのキラキラ（20粒）。opt で、粒の数と長さを変えられる（出し続けるときの控えめな粒に使う）
  function playSparkles(opt) {
    if (reduceMotion) return;
    opt = opt || {};
    var delayMax = opt.delayMax == null ? 200 : opt.delayMax;   // 粒ごとの始まりのばらつき
    var durMin = opt.durMin == null ? 500 : opt.durMin;         // 粒が光って消えるまでの最短
    var durRange = opt.durRange == null ? 200 : opt.durRange;   // 長さのばらつき
    addStyle();
    var rect = mirrorRect();
    var R = rect.size / 2 * 1.1;
    var unit = Math.max(8, rect.size * 0.045); // 画面サイズに合わせて粒の大きさを決める
    var wrap = document.createDocumentFragment();
    var nodes = [];
    var COUNT = opt.count || 20;
    for (var i = 0; i < COUNT; i++) {
      var isStar = i % 3 === 0; // 3つに1つが星形
      var angle = Math.random() * Math.PI * 2;
      var dist = R * (0.15 + Math.random() * 1.1); // 鏡の中〜縁の少し外
      var size = isStar ? unit * (1.9 + Math.random() * 1.1) : unit * (0.9 + Math.random() * 0.9);
      var sp = document.createElement("div");
      sp.className = "dressupFxSp";
      sp.style.left = (rect.cx + Math.cos(angle) * dist).toFixed(1) + "px";
      sp.style.top = (rect.cy + Math.sin(angle) * dist * 1.1).toFixed(1) + "px";
      sp.style.width = size.toFixed(1) + "px";
      sp.style.height = size.toFixed(1) + "px";
      sp.style.setProperty("--delay", Math.round(Math.random() * delayMax) + "ms");
      sp.style.setProperty("--d", Math.round(durMin + Math.random() * durRange) + "ms");
      var glow = document.createElement("i");
      glow.className = "g";
      sp.appendChild(glow);
      if (isStar) {
        var star = document.createElement("i");
        star.className = "s";
        star.style.left = "12%"; star.style.top = "12%"; star.style.right = "12%"; star.style.bottom = "12%";
        sp.appendChild(star);
      }
      wrap.appendChild(sp);
      nodes.push(sp);
    }
    (document.body || document.documentElement).appendChild(wrap);
    setTimeout(function () {
      nodes.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    }, delayMax + durMin + durRange + 50); // 最後の粒が消え終わる頃に片づける
  }

  // ---- 閉じる（CLOSE）まで、控えめなキラキラを出し続ける -------------------
  // 最初のキラキラのあと、鏡が表示されている間だけ、小さな粒を少しずつ出す。
  // CLOSE を押す／DressUpが閉じられる／鏡が隠れる／ページを離れる、のどれかで止まる（出ていた粒は、そのまま消える）。
  var AMBIENT_START_MS = 700;   // 最初のキラキラが落ち着く頃から始める
  var AMBIENT_EVERY_MS = 600;   // この間隔で、少しだけ出す
  var ambientTimer = null;
  var ambientStarter = null;

  function stopAmbient() {
    clearTimeout(ambientStarter);
    clearInterval(ambientTimer);
    ambientStarter = null;
    ambientTimer = null;
    document.removeEventListener("click", onAmbientClick, true);
    document.removeEventListener("mirror-dressup-closed", stopAmbient);
  }

  // CLOSEボタンを押したら止める（ボタン本来の動きは邪魔しない）
  function onAmbientClick(event) {
    var t = event.target;
    if (t && t.closest && t.closest("#mirrorCloseBtn, #mobile-mirrorCloseBtn")) stopAmbient();
  }

  function mirrorStillShown() {
    var v = document.getElementById("mirrorVisionWrap") || document.getElementById("mobile-mirrorVisionWrap");
    return !!v && window.getComputedStyle(v).display !== "none";
  }

  function startAmbient() {
    if (reduceMotion || ambientTimer || ambientStarter) return;
    document.addEventListener("click", onAmbientClick, true);
    document.addEventListener("mirror-dressup-closed", stopAmbient);
    ambientStarter = setTimeout(function () {
      ambientTimer = setInterval(function () {
        if (document.hidden) return; // 別のタブにいる間は出さない（溜めない）
        if (!mirrorStillShown()) { stopAmbient(); return; }
        playSparkles({ count: 2, delayMax: 100, durMin: 900, durRange: 400 });
      }, AMBIENT_EVERY_MS);
    }, AMBIENT_START_MS);
  }
  window.addEventListener("pagehide", stopAmbient);

  function playOnArrival() {
    var light = makeLight(LIGHT_PEAK); // 合成画面で最後に見えていた光と同じ濃さで始める
    document.documentElement.appendChild(light); // <body> がまだ無くても、先に覆っておく

    var finished = false;
    function clear(withSparkles) {
      if (finished) return;
      finished = true;
      document.removeEventListener("mirror-dressup", onReady);
      clearTimeout(giveUpTimer);

      var el = document.getElementById("dressupFxLight");
      if (!el) return;
      // 画像が描かれたあとで晴らし始める（2フレーム待つ）
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          el.style.transition = "opacity " + LIGHT_OUT_MS + "ms ease-out";
          el.style.opacity = "0";
          if (withSparkles) {
            setTimeout(function () {
              playSparkles();   // 最初のキラキラ
              startAmbient();   // そのあとは、CLOSEまで控えめに出し続ける
            }, Math.round(LIGHT_OUT_MS * SPARKLE_START_RATE));
          }
          setTimeout(removeLight, LIGHT_OUT_MS + 80);
        });
      });
    }
    function onReady() { clear(true); }

    // 既存処理が完成画像を鏡に入れたときに飛ばす通知（変更なし）
    document.addEventListener("mirror-dressup", onReady);
    // 画像が来ないとき（取り出せなかった等）は、光だけ消して終わる（キラキラは出さない）
    var giveUpTimer = setTimeout(function () { clear(false); }, WAIT_IMAGE_MAX_MS);
  }

  if (isMirrorRoomPage() && shouldPlayOnArrival()) {
    playOnArrival();
  }
})();
