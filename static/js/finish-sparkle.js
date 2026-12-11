/* =====================================================================
   finish-sparkle.js ― 合成が完成したときの、バラの枠まわりのキラキラ

   ・ノーマル合成（synthesis.html）とシンプル合成（simple-synthesis.html）で使う。
   ・完成プレビュー（#finalPreviewWrap）が表示された瞬間に、枠の中と周りへ
     小さな光の粒と星形を出す（ミラールームの DressUp の鏡と同じ見た目・同じ出方）。
       1) 最初の約1秒：少し多めのキラキラ
       2) そのあと：完成プレビューが出ている間、控えめなキラキラを少しずつ出し続ける
   ・合成の処理（保存・DressUp・リセット）には一切触らない。
     完成プレビューが表示されたかどうかを「見ているだけ」。
   ・画像素材は使わない（CSSとJavaScriptだけ）。スタイルはこのファイルが自分で追加する。
   ・動きを減らす設定（OSの「視差効果を減らす」など）のときは、何も出さない。
   ===================================================================== */
(function () {
  "use strict";

  var reduceMotion = false;
  try {
    reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  } catch (e) {}
  if (reduceMotion) return;

  var wrap = document.getElementById("finalPreviewWrap");
  if (!wrap) return;

  var AMBIENT_START_MS = 700; // 最初のキラキラが落ち着く頃から、控えめなキラキラを始める
  var AMBIENT_EVERY_MS = 600; // この間隔で、少しだけ出す

  // ---- スタイル（鏡のキラキラと同じ見た目。名前は別にして、ぶつからないようにする） ----
  function addStyle() {
    if (document.getElementById("finishFxStyle")) return;
    var css =
      ".finishFxSp{position:fixed;z-index:2147482990;pointer-events:none;opacity:0;" +
      "transform:translate(-50%,-50%) scale(0);animation:finishFxSp var(--d,700ms) ease-out var(--delay,0ms) forwards}" +
      ".finishFxSp i{position:absolute;left:0;top:0;right:0;bottom:0;display:block}" +
      ".finishFxSp .g{border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,1) 0%,rgba(255,222,140,.95) 28%,rgba(255,196,110,.55) 52%,rgba(255,196,110,0) 72%)}" +
      ".finishFxSp .s{background:linear-gradient(135deg,#fffdf4 15%,#ffd36e 100%);" +
      "clip-path:polygon(50% 0,60% 40%,100% 50%,60% 60%,50% 100%,40% 60%,0 50%,40% 40%)}" +
      "@keyframes finishFxSp{0%{opacity:0;transform:translate(-50%,-50%) scale(0) rotate(0deg)}" +
      "30%{opacity:1;transform:translate(-50%,-50%) scale(1) rotate(25deg)}" +
      "100%{opacity:0;transform:translate(-50%,-50%) scale(.35) rotate(80deg)}}";
    var style = document.createElement("style");
    style.id = "finishFxStyle";
    style.appendChild(document.createTextNode(css));
    (document.head || document.documentElement).appendChild(style);
  }

  function isShown() {
    if (!wrap.isConnected) return false;
    if (window.getComputedStyle(wrap).display === "none") return false;
    var r = wrap.getBoundingClientRect();
    return r.width > 20 && r.height > 20;
  }

  // 枠の中と周りに、小さな光の粒と星形を出す
  function playSparkles(opt) {
    opt = opt || {};
    var delayMax = opt.delayMax == null ? 200 : opt.delayMax;
    var durMin = opt.durMin == null ? 500 : opt.durMin;
    var durRange = opt.durRange == null ? 200 : opt.durRange;
    var count = opt.count || 20;
    addStyle();

    var r = wrap.getBoundingClientRect();
    var cx = r.left + r.width / 2;
    var cy = r.top + r.height / 2;
    var unit = Math.max(8, Math.min(r.width, r.height) * 0.045); // 枠の大きさに合わせて粒の大きさを決める

    var frag = document.createDocumentFragment();
    var nodes = [];
    for (var i = 0; i < count; i++) {
      var isStar = i % 3 === 0; // 3つに1つが星形
      var angle = Math.random() * Math.PI * 2;
      // 枠の中〜バラの縁の少し外（縦長の枠に合わせて、横と縦で広がりを変える）
      var dist = 0.15 + Math.random() * 1.0;
      var x = cx + Math.cos(angle) * (r.width / 2) * dist * 1.05;
      var y = cy + Math.sin(angle) * (r.height / 2) * dist * 1.05;
      var size = isStar ? unit * (1.9 + Math.random() * 1.1) : unit * (0.9 + Math.random() * 0.9);

      var sp = document.createElement("div");
      sp.className = "finishFxSp";
      sp.style.left = x.toFixed(1) + "px";
      sp.style.top = y.toFixed(1) + "px";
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
      frag.appendChild(sp);
      nodes.push(sp);
    }
    (document.body || document.documentElement).appendChild(frag);
    setTimeout(function () {
      nodes.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    }, delayMax + durMin + durRange + 50); // 最後の粒が消え終わる頃に片づける
  }

  // ---- 完成プレビューが出ている間だけ、控えめなキラキラを出し続ける ----
  var ambientStarter = null;
  var ambientTimer = null;

  function stop() {
    clearTimeout(ambientStarter);
    clearInterval(ambientTimer);
    ambientStarter = null;
    ambientTimer = null;
  }

  function start() {
    if (ambientStarter || ambientTimer) return;
    playSparkles(); // 最初の約1秒
    ambientStarter = setTimeout(function () {
      ambientStarter = null;
      ambientTimer = setInterval(function () {
        if (document.hidden) return; // 別のタブにいる間は出さない（溜めない）
        if (!isShown()) { stop(); return; }
        playSparkles({ count: 2, delayMax: 100, durMin: 900, durRange: 400 });
      }, AMBIENT_EVERY_MS);
    }, AMBIENT_START_MS);
  }

  // 完成プレビューが「隠れている → 表示された」に変わった瞬間だけ始める
  var wasShown = isShown();
  function check() {
    var now = isShown();
    if (now && !wasShown) start();
    if (!now && wasShown) stop();
    wasShown = now;
  }

  try {
    new MutationObserver(check).observe(wrap, { attributes: true, attributeFilter: ["style", "class", "hidden"] });
  } catch (e) {
    setInterval(check, 300); // MutationObserver が使えない古いブラウザ向け
  }
  window.addEventListener("pagehide", stop);
  // 戻るボタンで戻ってきたときは、今の表示に合わせて見張り直す
  window.addEventListener("pageshow", function () {
    stop();
    wasShown = false;
    check();
  });
})();
