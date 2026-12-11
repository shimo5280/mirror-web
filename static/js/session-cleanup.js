/* ============================================================
   static/js/session-cleanup.js
   ------------------------------------------------------------
   ログアウト・退会のとき、「合成の途中のデータ」だけを、このブラウザから消す。

   消すもの（作業用の一時データだけ）：
     ・sessionStorage の合成の進行状況・ミラールームからの引き継ぎ・演出の目印など
     ・カメラ（cameraWork）・背景透明化（bgRemoveWork）の作業途中の状態（変更29で追加）
       → ログアウトしたあと、同じ会員がもう一度ログインしても、ログアウト前の作業途中は戻らない
     ・合成アプリの一時画像置き場 IndexedDB "MirrorSynthesisTemp" の中身
   消さないもの：
     ・IndexedDB "MirrorStorageV2"（人物・服・完成画像・クローゼット・アルバム）には一切触れない
     ・ログインしていない普段の画面移動（HOMEで戻る・途中再開・30分ルール）には何もしない

   使いどころ：
     ・疑似スマホのログアウトフォーム（#authLogoutForm）の送信時：消してから、送信する
     ・退会の完了画面（<body data-clear-synthesis="1">）：開いた時に、消す
============================================================ */
(function () {
  "use strict";

  var SESSION_KEYS = [
    "synthesisProgress", "simpleSynthesisProgress", "synthesisRoomOutfitIds",
    "synthesisFromMirrorRoom", "mirrorAlbumFromAdd",
    "mirrorRoomDressUpCompositeId", "mirrorDressUpFx",
    // カメラ・背景透明化の作業途中（変更29）。一時画像は下の MirrorSynthesisTemp の中身ごと消える
    "cameraWork", "bgRemoveWork"
  ];
  var SESSION_PREFIXES = ["synthesisLastActive:"];

  function clearSession() {
    try {
      SESSION_KEYS.forEach(function (k) { sessionStorage.removeItem(k); });
      // 先に消す対象を全部集めてから消す（消しながら数えると、順番がずれて取りこぼすことがあるため。変更29で修正）
      var found = [];
      for (var i = 0; i < sessionStorage.length; i++) {
        var k = sessionStorage.key(i);
        if (k && SESSION_PREFIXES.some(function (p) { return k.indexOf(p) === 0; })) found.push(k);
      }
      found.forEach(function (k) { sessionStorage.removeItem(k); });
    } catch (e) { /* noop */ }
  }

  // MirrorSynthesisTemp の中身だけを空にする（無ければ何も作らない）
  function clearTempImages() {
    return new Promise(function (resolve) {
      try {
        if (!window.indexedDB) return resolve();
        var created = false;
        var open = indexedDB.open("MirrorSynthesisTemp");
        open.onupgradeneeded = function () { created = true; open.transaction.abort(); };
        open.onerror = function () { resolve(); };
        open.onblocked = function () { resolve(); };
        open.onsuccess = function () {
          var db = open.result;
          if (!db.objectStoreNames.contains("images")) { db.close(); return resolve(); }
          var tx = db.transaction("images", "readwrite");
          tx.objectStore("images").clear();
          tx.oncomplete = function () { db.close(); resolve(); };
          tx.onerror = tx.onabort = function () { db.close(); resolve(); };
        };
      } catch (e) { resolve(); }
    });
  }

  function clearAll() {
    clearSession();
    return clearTempImages();
  }
  window.MirrorSessionCleanup = { clearAll: clearAll };

  var form = document.getElementById("authLogoutForm");
  if (form) {
    var started = false;
    // 片づけてから、ログアウトを送る（片づけに時間がかかっても、1.5秒でログアウトは必ず進める）
    var cleanThenSend = function () {
      if (started) return;
      started = true;
      var sent = false;
      function send() { if (sent) return; sent = true; HTMLFormElement.prototype.submit.call(form); }
      setTimeout(send, 1500);
      clearAll().then(send, send);
    };
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      cleanThenSend();
    });
    // 疑似スマホのログインアイコン（smartphone.js）は form.submit() で直接送る。
    // この送り方では上の「submit」の合図が出ず、片づけが動かなかったため（変更29で修正）、
    // このフォームの submit() を「片づけてから送る」に置きかえる。smartphone.js は変えていない。
    form.submit = cleanThenSend;
  }

  if (document.body && document.body.dataset.clearSynthesis === "1") clearAll();
  else document.addEventListener("DOMContentLoaded", function () {
    if (document.body && document.body.dataset.clearSynthesis === "1") clearAll();
  });
})();
