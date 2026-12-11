/* ============================================================
   static/js/season-painting.js
   ------------------------------------------------------------
   ミラールームの絵画を、今の月に合わせて、季節の絵に自動で切り替える。
   ・PC版（#painting）とモバイル版（#mobile-painting）の両方に対応。
   ・既存のJSには触れない。画像のURLは、HTMLに書かれている絵画のURLの
     ファイル名の部分だけを差し替えるので、置き場所（images/seasons/）が
     変わっても、HTMLを直せば、そのまま動く。
   ・月は、見ている人のスマホ/パソコンの日付で判定する。
   ・動作確認用：アドレスの最後に ?season=winter のように付けると、その季節で表示する。
============================================================ */
(function () {
  "use strict";

  // ---- 季節の月の範囲（ここだけ直せば、範囲を変えられる）----
  //   各季節に、含める月（1〜12）を並べる。12か月が、どれか1つの季節に入るようにする。
  const SEASON_MONTHS = {
    spring: [3, 4, 5],
    summer: [6, 7, 8],
    autumn: [9, 10, 11],
    winter: [12, 1, 2]
  };

  function seasonOfMonth(month) {
    const names = Object.keys(SEASON_MONTHS);
    for (let i = 0; i < names.length; i++) {
      if (SEASON_MONTHS[names[i]].indexOf(month) !== -1) return names[i];
    }
    return null; // 範囲の設定漏れ：絵は変えない（HTMLに書かれたままにする）
  }

  function currentSeason() {
    // 動作確認用の指定（?season=winter など）。正しい季節名のときだけ使う
    try {
      const forced = new URLSearchParams(window.location.search).get("season");
      if (forced && Object.prototype.hasOwnProperty.call(SEASON_MONTHS, forced)) return forced;
    } catch (e) { /* 何もしない */ }
    return seasonOfMonth(new Date().getMonth() + 1); // getMonth() は 0〜11
  }

  function applySeason() {
    const season = currentSeason();
    if (!season) return;
    ["painting", "mobile-painting"].forEach(function (id) {
      const img = document.getElementById(id);
      if (!img) return;
      const original = img.getAttribute("src");
      if (!original) return;
      // …/images/seasons/summer.png の、ファイル名だけを差し替える
      const next = original.replace(/[^\/]+\.png(\?.*)?$/, season + ".png");
      if (next === original) return;
      // 読み込めなかったときは、元の絵に戻す（絵画が消えないように）
      img.addEventListener("error", function onError() {
        img.removeEventListener("error", onError);
        img.setAttribute("src", original);
      });
      img.setAttribute("src", next);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applySeason);
  } else {
    applySeason();
  }
})();
