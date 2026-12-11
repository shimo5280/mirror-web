/* ============================================================
   static/js/page-restore-guard.js
   ------------------------------------------------------------
   ブラウザの「戻る」で、前の画面が“そのまま復元”されたとき（bfcache）だけ動く、小さな見張り番。
   普通に開いたときは、何もしない。

   ・ミラールーム（/mirror, /mobile-mirror）：復元されたら、ページを読み直して、必ず最初の状態に戻す。
     （投影中の鏡・残像・キラキラ・クローゼットの開閉・季節の選択が、まとめて初期化される）
   ・ほかの画像を扱う画面：復元されたとき、ログイン中の会員が「最初に開いたときと同じ人」か確かめる。
     ログアウト済み、または別の会員なら、ページを読み直す（読み直すと、サーバーがログイン画面へ送る／正しい会員の画面になる）。
   ・復元された画面は、確認が済むまで隠す（以前の利用者の画像が一瞬見えるのを防ぐ）。

   消すものは何もない：保存済みの画像・クローゼット・アルバム（IndexedDB）には一切触れない。
   合成アプリの途中再開（HOME）と30分ルールにも触れない（合成画面は、この見張り番を読み込まない）。
============================================================ */
(function () {
  "use strict";

  var isMirrorRoom = /\/(mobile-)?mirror\/?$/.test(location.pathname);
  var ownerAtLoad; // undefined=まだ不明, null=ログインなし, 文字列=会員のキー

  function fetchOwner() {
    return fetch("/api/storage-owner", { cache: "no-store", credentials: "same-origin" })
      .then(function (res) { return res.ok ? res.json() : { ownerKey: null }; })
      .then(function (data) { return data && data.ownerKey ? String(data.ownerKey) : null; });
  }

  // 最初に開いたときの会員を覚えておく（失敗しても、ふだんの動作には影響しない）
  if (!isMirrorRoom) {
    fetchOwner().then(function (key) { ownerAtLoad = key; }).catch(function () {});
  }

  function hide() { document.documentElement.style.visibility = "hidden"; }
  function show() { document.documentElement.style.visibility = ""; }

  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return; // ふつうの読み込みでは、何もしない
    hide();
    var failSafe = setTimeout(show, 4000); // 何かあっても、画面が隠れたままにならない

    if (isMirrorRoom) {
      location.reload(); // 必ず最初の状態へ
      return;
    }
    fetchOwner().then(function (now) {
      if (now === null || (ownerAtLoad !== undefined && now !== ownerAtLoad)) {
        location.reload();
      } else {
        clearTimeout(failSafe);
        show();
      }
    }).catch(function () {
      clearTimeout(failSafe);
      show();
    });
  });
})();
