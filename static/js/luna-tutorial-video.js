/*
 * ルナの案内：チュートリアル動画を流す（PC用・スマホ用の案内所で共通）
 * ------------------------------------------------------------
 * ・案内の「チュートリアル動画」の中のボタン（.lunaVideoBtn）を押すと、案内の上に動画の画面（#lunaVideo）を重ねて出す
 * ・動画は、押したときに初めて読み込む（案内を開いただけでは通信しない）
 * ・閉じる（閉じるボタン・Escキー・暗い所を押す）と、動画を止めて、読み込みもやめる。案内は開いたまま
 * ・動画の一覧は templates/_luna_guide.html にある（ここは触らなくてよい）
 */
(function () {
  "use strict";

  function setup() {
    const box = document.getElementById("lunaVideo");
    const player = document.getElementById("lunaVideoPlayer");
    const title = document.getElementById("lunaVideoTitle");
    const closeBtn = document.getElementById("lunaVideoCloseBtn");
    if (!box || !player) return;
    let lastBtn = null;

    function open(btn) {
      lastBtn = btn;
      title.textContent = btn.dataset.videoTitle || "チュートリアル動画";
      player.src = btn.dataset.videoSrc;
      box.hidden = false;
      if (closeBtn) closeBtn.focus();
      const p = player.play();
      if (p && typeof p.catch === "function") p.catch(() => { /* 自動で始まらない端末では、再生ボタンを押してもらう */ });
    }
    function close() {
      if (box.hidden) return;
      player.pause();
      player.removeAttribute("src");   // 読み込みを止める（通信を続けない）
      player.load();
      box.hidden = true;
      if (lastBtn) lastBtn.focus();
    }

    document.querySelectorAll(".lunaVideoBtn").forEach((btn) => {
      btn.addEventListener("click", () => open(btn));
    });
    if (closeBtn) closeBtn.addEventListener("click", close);
    box.addEventListener("click", (e) => { if (e.target === box) close(); });
    // Esc：動画が開いているときは、動画だけを閉じる（案内は閉じない）
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !box.hidden) {
        e.stopImmediatePropagation();
        close();
      }
    }, true);
    // 戻るボタンでこの画面に戻ったとき、動画が開いたままにならないようにする
    window.addEventListener("pageshow", () => { if (!box.hidden) close(); });
    // 案内そのものを閉じたら、動画も閉じる
    const guide = document.getElementById("lunaGuide");
    if (guide && "MutationObserver" in window) {
      new MutationObserver(() => { if (guide.hidden) close(); }).observe(guide, { attributes: true, attributeFilter: ["hidden"] });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();
})();
