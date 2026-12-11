/* ============================================================
   static/auth/withdraw-cleanup.js
   ------------------------------------------------------------
   退会の完了画面で、「この端末の画像を、今すぐ削除する」ボタンを押したときだけ、
   このブラウザ（IndexedDB "MirrorStorageV2"）に保存されている
   「退会した会員の分だけ」の画像とクローゼットの記録を消す（押さなければ何も消さない。復活したときに使える）。
   ・消すのは、ownerKey（例: user:12）が一致するものだけ。ほかの会員の分には触れない。
   ・データベースが無い（初めて開く）場合は、何も作らずに終わる。
   既存のJSには触れない。
============================================================ */
(function () {
  "use strict";
  const status = document.getElementById("cleanupStatus");
  const button = document.getElementById("cleanupBtn");
  const key = document.body.dataset.ownerKey || "";
  function say(text) { if (status) status.textContent = text; }
  if (!button) return;
  button.addEventListener("click", function () {
    if (!window.confirm("この端末に保存されているあなたの画像・クローゼットを削除します。復活しても、元に戻せません。よろしいですか？")) return;
    button.disabled = true;
    cleanup();
  });

  function cleanup() {
  if (!key || !window.indexedDB) { say("この端末に保存された画像はありません。"); return; }

  let created = false;
  const open = indexedDB.open("MirrorStorageV2"); // バージョンを指定しない＝今あるものをそのまま開く
  open.onupgradeneeded = function () {
    created = true;            // まだ無かった：作らずに中止する
    open.transaction.abort();
  };
  open.onerror = function () {
    say(created ? "この端末に保存された画像はありません。" : "この端末の画像を削除できませんでした。ブラウザの設定から、サイトのデータを削除してください。");
  };
  open.onsuccess = function () {
    const db = open.result;
    const names = ["assets", "closet"].filter(function (n) { return db.objectStoreNames.contains(n); });
    if (!names.length) { db.close(); say("この端末に保存された画像はありません。"); return; }
    const tx = db.transaction(names, "readwrite");
    if (names.indexOf("assets") !== -1) {
      const cursorReq = tx.objectStore("assets").index("ownerKey").openCursor(IDBKeyRange.only(key));
      cursorReq.onsuccess = function () {
        const cursor = cursorReq.result;
        if (cursor) { cursor.delete(); cursor.continue(); }
      };
    }
    if (names.indexOf("closet") !== -1) tx.objectStore("closet").delete(key);
    tx.oncomplete = function () { db.close(); say("この端末に保存されていた画像を削除しました。"); };
    tx.onerror = tx.onabort = function () {
      db.close();
      say("この端末の画像を削除できませんでした。ブラウザの設定から、サイトのデータを削除してください。");
    };
  };
  }
})();
