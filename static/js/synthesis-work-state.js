/* ============================================================
   synthesis-work-state.js
   ------------------------------------------------------------
   合成アプリ（通常合成・シンプル合成）の「作業途中の状態」を扱う共通部品。

   ・最後の操作の時刻を sessionStorage に記録し、30分以上たっていたら
     作業状態を破棄する（画面を開いたままの場合も、HOMEで離れた場合も、
     スマホがスリープした場合も、時刻の差で判定する）。
   ・V2に無い画像（カメラで撮った直後の写真など）だけを、この部品専用の
     IndexedDB（MirrorSynthesisTemp）に一時的に置く。V2（MirrorStorageV2）には
     一切触れない。破棄するときは、この一時保管分も一緒に消す。
   ・消すのは「作業状態」だけ。V2に保存済みの人物・服・完成画像は消さない。

   公開API： window.SynthesisWorkState.create({ name, keys, onExpire? })
     touch() / isExpired() / clear() / expire() / startWatch()
     saveImage(slot, dataUrl) / loadImage(slot)
   ============================================================ */

(function (root) {
  "use strict";

  const IDLE_MS = 30 * 60 * 1000; // 30分
  const DB_NAME = "MirrorSynthesisTemp";
  const STORE = "images";

  /* ---------- 一時画像置き場（V2に無い画像だけ） ---------- */

  let dbPromise = null;

  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve) => {
      try {
        if (!root.indexedDB) return resolve(null);
        const req = root.indexedDB.open(DB_NAME, 1);
        req.onupgradeneeded = () => {
          req.result.createObjectStore(STORE);
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(null);
        req.onblocked = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
    return dbPromise;
  }

  // fn(store) が返すIDBRequestの結果を返す。失敗時は null（例外は投げない）
  function run(mode, fn) {
    return openDb().then((db) => {
      if (!db) return null;
      return new Promise((resolve) => {
        try {
          const tx = db.transaction(STORE, mode);
          const req = fn(tx.objectStore(STORE));
          tx.oncomplete = () => resolve(req ? req.result : null);
          tx.onerror = () => resolve(null);
          tx.onabort = () => resolve(null);
        } catch (e) {
          resolve(null);
        }
      });
    });
  }

  /* ---------- 名前ごとの作業状態 ---------- */

  function create(cfg) {
    const name = cfg.name;
    const keys = cfg.keys || [];
    const idleMs = cfg.idleMs || IDLE_MS;
    const LAST_KEY = "synthesisLastActive:" + name;
    const prefix = name + ":";

    let timer = null;
    let lastWrite = 0;

    function readLast() {
      try {
        const v = Number(sessionStorage.getItem(LAST_KEY));
        return v > 0 ? v : null;
      } catch (e) {
        return null;
      }
    }

    function hasWork() {
      try {
        return keys.some((k) => sessionStorage.getItem(k) !== null);
      } catch (e) {
        return false;
      }
    }

    // 作業状態が残っていて、最後の操作から30分以上たっている（時刻が無い古い状態も期限切れ扱い）
    function isExpired() {
      if (!hasWork()) return false;
      const last = readLast();
      if (last === null) return true;
      return Date.now() - last >= idleMs;
    }

    function clearImages() {
      return run("readwrite", (store) =>
        store.delete(root.IDBKeyRange.bound(prefix, prefix + "￿"))
      );
    }

    // 作業状態（sessionStorageの進行状況）と一時画像を消す。V2には触れない。
    // sessionStorage側は同期で消えるので、呼んだ直後から「何も無い状態」として読める。
    function clear() {
      lastWrite = 0;
      try {
        keys.forEach((k) => sessionStorage.removeItem(k));
        sessionStorage.removeItem(LAST_KEY);
      } catch (e) {
        /* noop */
      }
      return clearImages();
    }

    function expire() {
      clear().then(() => {
        if (typeof cfg.onExpire === "function") cfg.onExpire();
        else root.location.reload();
      });
    }

    function writeLast(force) {
      const now = Date.now();
      if (!force && now - lastWrite < 1000) return;
      lastWrite = now;
      try {
        sessionStorage.setItem(LAST_KEY, String(now));
      } catch (e) {
        /* noop */
      }
    }

    function schedule() {
      clearTimeout(timer);
      const last = readLast() || Date.now();
      const wait = Math.max(1000, last + idleMs - Date.now() + 100);
      timer = setTimeout(check, wait);
    }

    function check() {
      if (isExpired()) expire();
      else schedule();
    }

    // 「いま操作した」と記録する。すでに30分たっていた古い状態が残っていれば、先に破棄する
    function touch() {
      if (isExpired()) clear();
      writeLast(false);
      schedule();
    }

    function onUserActivity() {
      // スリープなどでタイマーが遅れていた場合、操作の記録で古い状態が生き返らないようにする
      if (isExpired()) {
        expire();
        return;
      }
      writeLast(false);
      schedule();
    }

    function startWatch() {
      ["pointerdown", "click", "input", "change", "keydown", "wheel"].forEach((ev) => {
        document.addEventListener(ev, onUserActivity, { passive: true, capture: true });
      });
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") check();
      });
      root.addEventListener("pageshow", check);
      root.addEventListener("focus", check);
      writeLast(true);
      schedule();
    }

    function saveImage(slot, dataUrl) {
      return run("readwrite", (store) => store.put(dataUrl, prefix + slot)).then(
        (r) => r !== null
      );
    }

    function loadImage(slot) {
      return run("readonly", (store) => store.get(prefix + slot)).then((r) =>
        typeof r === "string" && r ? r : null
      );
    }

    return { touch, isExpired, clear, expire, startWatch, saveImage, loadImage };
  }

  root.SynthesisWorkState = { create, IDLE_MS };
})(typeof window !== "undefined" ? window : globalThis);
