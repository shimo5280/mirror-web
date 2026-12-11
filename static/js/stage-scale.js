/* =====================================================================
   stage-scale.js ― PC画面を「舞台」ごと、同じ比率で拡大・縮小する
   ---------------------------------------------------------------------
   ・ボタンや家具の位置は、フルスクリーン（1680×990）のときの大きさで合わせてある。
     ウィンドウの大きさが変わっても位置関係がくずれないように、
     その 1680×990 の「舞台」を、画面に全部入る倍率で拡大・縮小する（上下か左右に帯が出る形）。
   ・ここでは倍率を計算して、CSS の変数 --stage-scale に入れるだけ。
     実際に舞台を縮めるのは pc-stage.css（ページごとの舞台の枠に transform: scale(...)）。
   ・基準の大きさは、読み込むときの data-base-w / data-base-h で変えられる（無ければ 1680×990）。
   ・<head> の中で読み込む（画面が出る前に倍率を決めて、一瞬ずれて見えるのを防ぐ）。
   ===================================================================== */
(function () {
  "use strict";
  var me = document.currentScript;
  var BASE_W = Number(me && me.dataset.baseW) || 1680;
  var BASE_H = Number(me && me.dataset.baseH) || 990;
  var root = document.documentElement;

  function update() {
    var k = Math.min(window.innerWidth / BASE_W, window.innerHeight / BASE_H);
    if (!isFinite(k) || k <= 0) k = 1;
    root.style.setProperty("--stage-scale", k.toFixed(4));
  }

  update();
  window.addEventListener("resize", update);
  window.addEventListener("orientationchange", update);
  window.addEventListener("pageshow", update); // 戻るボタンで戻ってきたとき
})();
