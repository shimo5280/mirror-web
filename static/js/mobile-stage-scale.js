/* ============================================================
   mobile-stage-scale.js — スマホ版ミラールームの「舞台」の倍率
   ------------------------------------------------------------
   ・3つの部屋（.mobile-mirrorWrap / .mobile-mirrorLeftWrap / .mobile-mirrorRightWrap）は、
     390×844 の画面で合わせた配置のまま、画面の高さに合わせて丸ごと拡大・縮小する（mobile-mirror.css）。
   ・ここでは、その倍率（いまの部屋の高さ ÷ 844）を CSS の --mobile-stage-scale に入れるだけ。
     家具の位置や大きさの数字は、CSS のまま（390×844 のときの値）で直せばよい。
   ・画面の回転や、スマホのアドレスバーの出入りで高さが変わったときも、計算し直す。
   ============================================================ */
(function () {
  "use strict";

  var BASE_HEIGHT = 844; // 配置を合わせた画面の高さ（iPhone 12 Pro などの 390×844）

  function roomHeight() {
    // いま見えている部屋の高さ（部屋は 100vh。背景も同じ高さに合わせて表示される）
    var ids = ["pageTop", "pageRoomLeft", "pageRoomRight"];
    for (var i = 0; i < ids.length; i++) {
      var el = document.getElementById(ids[i]);
      if (el && el.offsetHeight > 0) return el.offsetHeight;
    }
    return window.innerHeight || BASE_HEIGHT;
  }

  function apply() {
    var scale = roomHeight() / BASE_HEIGHT;
    if (!(scale > 0)) scale = 1;
    document.documentElement.style.setProperty("--mobile-stage-scale", String(scale));
  }

  apply();
  window.addEventListener("resize", apply);
  window.addEventListener("orientationchange", apply);
  window.addEventListener("pageshow", apply);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", apply);
  document.addEventListener("DOMContentLoaded", apply);
})();
