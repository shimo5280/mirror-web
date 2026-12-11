/* ============================================================
   mirror-storage-v2.js
   ------------------------------------------------------------
   新ストレージ仕様書 STEP 1
   ミラー全体で使う画像を一元管理する、新しい独立したストレージ。

   ・既存の window.MirrorStorage（mirror-shared.js）とは完全に別物。
     データベース名・保存先ともに独立しており、既存のストレージ処理や
     既存の保存済み画像には一切触れない。
   ・このファイルはまだどの画面からも読み込まれていない
     （合成アプリ・ミラールームへの接続はSTEP 2以降で行う）。
   ・会員の識別だけは、既存サーバーの /api/storage-owner を使う
     （これは「誰がログイン中か」をサーバーに聞くだけの既存API呼び出しで、
     既存のストレージ処理そのものを流用するものではない）。

   公開API： window.MirrorStorageV2
     - registerPerson(dataUrl, extra?)    人物画像の登録
     - registerOutfit(dataUrl, extra?)    服画像の登録
     - registerComposite(dataUrl, extra?) 合成済み画像の登録
     - registerAlbum(dataUrl, extra?)     アルバム用画像の登録
     - addCompositeToAlbum(compositeId)   合成済み画像をアルバムにも登録（元は残す）
     - list(filter?)                      保存画像一覧（{type:"person"}等で絞り込み可）
     - get(id)                            画像IDによる個別取得
     - remove(id)                         不要画像の削除
     - TYPES                              現在扱える画像種類の一覧（将来追加可能）
     - closet.get() / setSlot(season, slot, id) / clearSlot(season, slot)
                                          クローゼット（季節5つ × 5枠）の記録。
                                          画像本体はコピーせず、画像IDだけを記録する。
                                          対象は outfit（服）の画像だけ。
   ============================================================ */

(function (root) {
  "use strict";

  /* ---------------- 会員の切り替えの見張り（共通基盤 第2段階） ----------------
     サーバーは、ログイン中の会員ごとに違う目印（クッキー mirror_wtag。会員IDは読み取れない文字列）を付ける。
     ・この画面を開いた時点の目印を覚える。
     ・前に開いた画面（同じタブ）と目印が違えば、別の会員に切り替わった（またはログアウトした）ので、
       前の会員の「作業途中のデータ」（合成・カメラ・透明化の途中、ミラールームからの引き継ぎなど）を、
       各画面が読み込む前に消す。保存済みの画像（このストレージ）には触れない。
     ・画面を開いたまま、別のタブでログアウト・別の会員でログインした場合は、画面に戻ったときに
       目印の変化に気づいて、画面を読み込み直す（ログアウトならログイン画面へ。前の会員の画像は出さない）。
     このファイルは、作業途中のデータを使う各画面のJSより先に読み込まれている。 */
  const WORK_TAG_COOKIE = "mirror_wtag";
  const WORK_TAG_SEEN = "mirrorWorkOwnerTag";
  // 作業途中のデータ（sessionStorage）。ログアウト時の片づけ（session-cleanup.js）と同じもの＋カメラ・透明化
  const WORK_SESSION_KEYS = [
    "synthesisProgress", "simpleSynthesisProgress", "synthesisRoomOutfitIds",
    "synthesisFromMirrorRoom", "mirrorAlbumFromAdd",
    "mirrorRoomDressUpCompositeId", "mirrorDressUpFx",
    "cameraWork", "bgRemoveWork"
  ];
  const WORK_SESSION_PREFIXES = ["synthesisLastActive:"];

  function readWorkTag() {
    try {
      const m = ("; " + (root.document ? root.document.cookie : "")).match(/; mirror_wtag=([^;]*)/);
      return m ? decodeURIComponent(m[1]) : "";
    } catch (e) {
      return "";
    }
  }

  function clearOtherMembersWork() {
    try {
      WORK_SESSION_KEYS.forEach((k) => sessionStorage.removeItem(k));
      // 先に消す対象を全部集めてから消す（消しながら数えると、順番がずれて取りこぼすことがあるため）
      const found = [];
      for (let i = 0; i < sessionStorage.length; i++) {
        const k = sessionStorage.key(i);
        if (k && WORK_SESSION_PREFIXES.some((p) => k.indexOf(p) === 0)) found.push(k);
      }
      found.forEach((k) => sessionStorage.removeItem(k));
    } catch (e) { /* noop */ }
    // 合成などの一時画像置き場（MirrorSynthesisTemp）を空にする（無ければ何も作らない）
    try {
      if (!root.indexedDB) return;
      const open = root.indexedDB.open("MirrorSynthesisTemp");
      open.onupgradeneeded = () => { try { open.transaction.abort(); } catch (e) { /* noop */ } };
      open.onsuccess = () => {
        const tdb = open.result;
        if (!tdb.objectStoreNames.contains("images")) { tdb.close(); return; }
        const tx = tdb.transaction("images", "readwrite");
        tx.objectStore("images").clear();
        tx.oncomplete = tx.onerror = tx.onabort = () => tdb.close();
      };
    } catch (e) { /* noop */ }
  }

  const pageWorkTag = readWorkTag();
  (function guardWorkOwner() {
    try {
      const seen = sessionStorage.getItem(WORK_TAG_SEEN);
      if (seen !== null && seen !== pageWorkTag) clearOtherMembersWork();
      if (pageWorkTag) sessionStorage.setItem(WORK_TAG_SEEN, pageWorkTag);
      else sessionStorage.removeItem(WORK_TAG_SEEN);
    } catch (e) { /* sessionStorage が使えない環境では、何もしない */ }
  })();

  // 画面を開いた後に、ログアウト・別の会員への切り替えがあったか
  function memberChangedSinceLoad() {
    return readWorkTag() !== pageWorkTag;
  }

  function reloadIfMemberChanged() {
    if (memberChangedSinceLoad()) {
      try { root.location.reload(); } catch (e) { /* noop */ }
      return true;
    }
    return false;
  }

  if (root.document && root.addEventListener) {
    root.document.addEventListener("visibilitychange", () => {
      if (root.document.visibilityState === "visible") reloadIfMemberChanged();
    });
    root.addEventListener("pageshow", reloadIfMemberChanged);
    root.addEventListener("focus", reloadIfMemberChanged);
  }

  const DB_NAME = "MirrorStorageV2";
  const DB_VERSION = 2; // 2: クローゼットの記録（closet）を追加。既存の assets はそのまま残る
  const STORE_ASSETS = "assets";
  const STORE_CLOSET = "closet";

  // 将来的にカテゴリを追加できるよう、配列で管理する。
  // 新しい種類を増やす場合は、ここに文字列を追加するだけでよい。
  const TYPES = ["person", "outfit", "composite", "album"];

  // アルバムに登録できる枚数の上限（無料版：4枚 × 5ページ = 20枚）。
  // アルバムは思い出を残す場所なので、追加だけができて、画面からは削除しない。
  // 将来の有料版で枚数を増やすときは、この数字（や判定）を変える。
  const ALBUM_FREE_LIMIT = 20;

  // 無料Web版で保存できる枚数の上限（種類ごと。合計110枚）。
  //   人物 10枚 ／ 服 50枚（クローゼット25枚＋予備25枚）／ 合成済み 30枚 ／ アルバム 20枚
  // 上限に達したら、新しく保存しないだけ。すでに保存されている画像は、ここでは一切消さない。
  // 旧ストレージからの自動の引っ越し（id が legacy_ で始まるもの）は、本人の画像を失わないよう数えずに通す。
  const FREE_LIMITS = Object.freeze({
    person: 10,
    outfit: 50,
    composite: 30,
    album: ALBUM_FREE_LIMIT
  });

  const LIMIT_NAMES = { person: "人物の写真", outfit: "服・素材の写真", composite: "合成済みの写真" };

  // 上限に達したときに画面へ出す文（どの画面から保存しても同じ文になるよう、ここで作る）
  function limitMessage(type) {
    return LIMIT_NAMES[type] + "は" + FREE_LIMITS[type] +
      "枚まで保存できます。いらない写真を削除してから、もう一度保存してね。";
  }

  /* ---------------- IndexedDB 基盤（この新ストレージ専用） ---------------- */

  let dbPromise = null;

  function openDB() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);

      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains(STORE_ASSETS)) {
          const store = db.createObjectStore(STORE_ASSETS, { keyPath: "id" });
          store.createIndex("ownerKey", "ownerKey", { unique: false });
        }
        if (!db.objectStoreNames.contains(STORE_CLOSET)) {
          db.createObjectStore(STORE_CLOSET, { keyPath: "ownerKey" });
        }
      };

      req.onsuccess = () => {
        const db = req.result;
        db.onversionchange = () => {
          db.close();
          dbPromise = null;
        };
        resolve(db);
      };

      req.onerror = () => reject(req.error);
    });
  }

  function getDB() {
    if (!dbPromise) dbPromise = openDB();
    return dbPromise;
  }

  function idbGetAll(storeName) {
    return getDB().then(
      (db) =>
        new Promise((resolve, reject) => {
          const tx = db.transaction(storeName, "readonly");
          const req = tx.objectStore(storeName).getAll();
          req.onsuccess = () => resolve(req.result || []);
          req.onerror = () => reject(req.error);
        })
    );
  }

  function idbGet(storeName, key) {
    return getDB().then(
      (db) =>
        new Promise((resolve, reject) => {
          const tx = db.transaction(storeName, "readonly");
          const req = tx.objectStore(storeName).get(key);
          req.onsuccess = () => resolve(req.result || null);
          req.onerror = () => reject(req.error);
        })
    );
  }

  function idbPut(storeName, value) {
    return getDB().then(
      (db) =>
        new Promise((resolve, reject) => {
          const tx = db.transaction(storeName, "readwrite");
          tx.objectStore(storeName).put(value);
          tx.oncomplete = () => resolve(value);
          tx.onerror = () => reject(tx.error);
        })
    );
  }

  function idbDelete(storeName, key) {
    return getDB().then(
      (db) =>
        new Promise((resolve, reject) => {
          const tx = db.transaction(storeName, "readwrite");
          tx.objectStore(storeName).delete(key);
          tx.oncomplete = () => resolve(true);
          tx.onerror = () => reject(tx.error);
        })
    );
  }

  /* ---------------- 所有ユーザーの識別 ----------------
     「誰の画像か」はサーバーに問い合わせて得た会員キーで区別する。
     会員キー＝「保存領域ID（環境）＋会員ID」（例: "m:3f9c…:user:1"。common/storage_owner.py）。
     以前の形（"user:1"）の画像は、どの環境のものか確かめられないため、今の会員の画像としては扱わない
     （表示も削除もしない）。
     画面やURLから受け取った値は使わない。既存のストレージ（mirror-shared.js）と
     同じ考え方だが、コードは共有しておらず、このファイル単独で成立する。 */

  let ownerPromise = null;

  function fetchOwnerKey() {
    return fetch("/api/storage-owner", {
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => (data && data.ownerKey ? String(data.ownerKey) : null))
      .catch(() => null);
  }

  function getOwnerKey() {
    if (!ownerPromise) {
      ownerPromise = fetchOwnerKey().then((key) => {
        if (!key) ownerPromise = null; // ログインしていない: 次回また確認する
        return key;
      });
    }
    return ownerPromise;
  }

  async function requireOwnerKey() {
    // 画面を開いた後にログアウト・別の会員に切り替わっていたら、前の会員として読み書きしない
    if (reloadIfMemberChanged()) {
      ownerPromise = null;
      throw new Error(
        "ログインの状態が変わったため、画面を読み込み直します。"
      );
    }
    const key = await getOwnerKey();
    if (!key) {
      throw new Error(
        "ログインしていないため、ストレージを使えません。ログインしてからお試しください。"
      );
    }
    return key;
  }

  /* ---------------- 画像データモデル ---------------- */

  function makeId() {
    return "mstore_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
  }

  function assertKnownType(type) {
    if (!TYPES.includes(type)) {
      throw new Error("未対応の画像種類です: " + type);
    }
  }

  function normalizeAsset(input) {
    const now = new Date().toISOString();
    return {
      id: input.id || makeId(),
      type: input.type,
      // 画像本体（データURL）または画像URL。どちらもこの1つのフィールドに入れる。
      dataUrl: input.dataUrl,
      ownerKey: input.ownerKey,
      createdAt: input.createdAt || now,
      // 表示用の名前（任意）。無ければ付けない
      ...(typeof input.label === "string" && input.label ? { label: input.label } : {}),
      // アルバムに登録した写真の、元になった合成済み画像のID（任意）
      ...(typeof input.sourceId === "string" && input.sourceId ? { sourceId: input.sourceId } : {})
    };
  }

  /* ---------------- 登録・一覧・取得・削除 ---------------- */

  async function register(type, dataUrl, extra) {
    assertKnownType(type);

    if (!dataUrl || typeof dataUrl !== "string") {
      throw new Error("画像データ（dataUrlまたは画像URL）が必要です");
    }

    const ownerKey = await requireOwnerKey();

    // アルバムは上限まで。上限に達していたら、登録しない
    if (type === "album") {
      const all = await idbGetAll(STORE_ASSETS);
      const count = all.filter((a) => a.ownerKey === ownerKey && a.type === "album").length;
      if (count >= ALBUM_FREE_LIMIT) {
        const err = new Error(
          "アルバムに登録できるのは" + ALBUM_FREE_LIMIT + "枚までです。"
        );
        err.code = "ALBUM_FULL";
        throw err;
      }
    } else if (FREE_LIMITS[type] && !String((extra && extra.id) || "").startsWith("legacy_")) {
      // 人物・服・合成済みも、種類ごとの上限まで。上限に達していたら、登録しない（既存の画像は消さない）
      const all = await idbGetAll(STORE_ASSETS);
      const count = all.filter((a) => a.ownerKey === ownerKey && a.type === type).length;
      if (count >= FREE_LIMITS[type]) {
        const err = new Error(limitMessage(type));
        err.code = "LIMIT_REACHED";
        err.limitType = type;
        err.limit = FREE_LIMITS[type];
        throw err;
      }
    }

    const asset = normalizeAsset(
      Object.assign({}, extra, { type, dataUrl, ownerKey })
    );

    await idbPut(STORE_ASSETS, asset);
    // 初めて写真を保存したとき、ルナから「プライベートモードでは消える」ことを伝える（下の FirstSaveNotice）。
    // 旧ストレージからの自動の引っ越し（id が legacy_ で始まる）は、本人が保存したものではないので数えない。
    if (type !== "album" && !String(asset.id).startsWith("legacy_")) FirstSaveNotice.onSaved();
    return asset;
  }

  async function list(filter) {
    const ownerKey = await requireOwnerKey();
    const all = await idbGetAll(STORE_ASSETS);

    let items = all.filter((a) => a.ownerKey === ownerKey);

    if (filter && filter.type) {
      items = items.filter((a) => a.type === filter.type);
    }

    items.sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));
    return items;
  }

  async function get(id) {
    const ownerKey = await requireOwnerKey();
    const item = await idbGet(STORE_ASSETS, id);
    // ほかの会員の画像は「ない」ものとして扱う
    return item && item.ownerKey === ownerKey ? item : null;
  }

  async function remove(id) {
    const ownerKey = await requireOwnerKey();
    const item = await idbGet(STORE_ASSETS, id);
    if (!item || item.ownerKey !== ownerKey) return false;

    await idbDelete(STORE_ASSETS, id);
    // 画像を削除したら、クローゼットの枠からも外す（IDだけ残らないように）
    await closetForget(ownerKey, [id]);
    return true;
  }

  /* ---------------- クローゼット（季節5つ × 5枠） ----------------
     会員ごとに、各季節の5枠へ「画像のID」だけを記録する（画像本体はコピーしない）。
     季節のキーは部屋のクローゼット（room.js の closetData）と同じ。 */

  const CLOSET_SEASONS = ["spring", "summer", "autumn", "winter", "cosplay"];
  const CLOSET_SLOTS = 5;

  function normalizeCloset(ownerKey, record) {
    const seasons = {};
    const saved = record && record.seasons ? record.seasons : {};
    CLOSET_SEASONS.forEach((season) => {
      const slots = Array.isArray(saved[season]) ? saved[season] : [];
      seasons[season] = [];
      for (let i = 0; i < CLOSET_SLOTS; i++) {
        seasons[season].push(typeof slots[i] === "string" && slots[i] ? slots[i] : null);
      }
    });
    return { ownerKey, seasons, updatedAt: (record && record.updatedAt) || null };
  }

  function checkSlot(season, slot) {
    if (!CLOSET_SEASONS.includes(season)) throw new Error("季節の指定が正しくありません");
    if (!Number.isInteger(slot) || slot < 0 || slot >= CLOSET_SLOTS) {
      throw new Error("枠の指定が正しくありません");
    }
  }

  async function closetPut(record) {
    record.updatedAt = new Date().toISOString();
    await idbPut(STORE_CLOSET, record);
    return record;
  }

  /** 削除された画像のIDを、その会員のクローゼットから外す */
  async function closetForget(ownerKey, ids) {
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    let changed = false;
    CLOSET_SEASONS.forEach((season) => {
      record.seasons[season] = record.seasons[season].map((id) => {
        if (id && ids.includes(id)) {
          changed = true;
          return null;
        }
        return id;
      });
    });
    if (changed) await closetPut(record);
  }

  /** ログイン中の会員のクローゼットの記録（各枠の画像IDだけ）。読むだけで、何も書き換えない。
      アプリへの引き継ぎファイル（handoff.js）で、クローゼットの並びも一緒に渡すために使う */
  async function closetIds() {
    const ownerKey = await requireOwnerKey();
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    const result = {};
    CLOSET_SEASONS.forEach((season) => { result[season] = record.seasons[season].slice(); });
    return result;
  }

  /** ログイン中の会員のクローゼット。画像が無くなっている枠は空にして返す */
  async function closetGet() {
    const ownerKey = await requireOwnerKey();
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    const all = await idbGetAll(STORE_ASSETS);
    const byId = new Map(all.filter((a) => a.ownerKey === ownerKey).map((a) => [a.id, a]));
    const missing = [];
    const result = {};
    CLOSET_SEASONS.forEach((season) => {
      result[season] = record.seasons[season].map((id) => {
        if (!id) return null;
        const image = byId.get(id);
        if (!image) {
          missing.push(id);
          return null;
        }
        return image;
      });
    });
    if (missing.length) await closetForget(ownerKey, missing);
    return result;
  }

  /** 枠に画像を登録する（ログイン中の会員の outfit の画像だけ） */
  async function closetSetSlot(season, slot, imageId) {
    checkSlot(season, slot);
    const image = await get(imageId);
    if (!image) throw new Error("ストレージに画像が見つかりません");
    if (image.type !== "outfit") throw new Error("クローゼットには「服」の画像だけを登録できます");
    const record = normalizeCloset(image.ownerKey, await idbGet(STORE_CLOSET, image.ownerKey));
    record.seasons[season][slot] = image.id;
    await closetPut(record);
    return image;
  }

  /** 枠を空にする（画像本体は削除しない） */
  async function closetClearSlot(season, slot) {
    checkSlot(season, slot);
    const ownerKey = await requireOwnerKey();
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    record.seasons[season][slot] = null;
    await closetPut(record);
    return true;
  }

  /* ---------------- STEP 2: 合成アプリへ渡すための出口 ----------------
     「最新画像」のようなあいまいな指定ではなく、必ず画像IDで1枚を
     特定して取得するための関数。既存の register/list/get/remove は
     ここでは変更していない（get()をそのまま呼ぶだけなので、
     他ユーザーの画像を取得できないという既存の所有者チェックも
     そのまま維持される）。 */

  async function getForSynthesis(id, expectedType) {
    if (!id) {
      throw new Error("画像IDが指定されていません");
    }

    const item = await get(id);

    if (!item) {
      throw new Error(
        "指定された画像が見つかりません（削除済み、または他ユーザーの画像です）"
      );
    }

    if (item.type !== "person" && item.type !== "outfit") {
      throw new Error("合成アプリへ渡せるのは person または outfit の画像だけです");
    }

    if (expectedType && item.type !== expectedType) {
      throw new Error(
        "画像の種類が一致しません（指定: " + expectedType + " / 実際: " + item.type + "）"
      );
    }

    return item;
  }

  /* ---------------- アルバム ----------------
     合成済み（composite）の写真を、アルバム（type:"album"）にも登録する。
     元の合成済みの画像は消さず、同じ内容のコピーをアルバム側に持つ。
     アルバム側のIDは「album_」＋元の画像のID で固定なので、同じ写真を
     何度登録しても二重にならない（登録済みなら already:true を返す）。
     合成済みストレージ側・アルバム側のどちらから登録しても、この関数を通る。 */

  async function addCompositeToAlbum(compositeId) {
    if (!compositeId) throw new Error("画像IDが指定されていません");

    const source = await get(compositeId);
    if (!source) {
      throw new Error("合成済みの画像が見つかりません（削除済み、または他ユーザーの画像です）");
    }
    if (source.type !== "composite") {
      throw new Error("アルバムに登録できるのは合成済みの画像だけです");
    }

    const albumId = "album_" + source.id;
    const existing = await get(albumId);
    if (existing) return { asset: existing, already: true };

    const asset = await register("album", source.dataUrl, {
      id: albumId,
      sourceId: source.id
    });
    return { asset, already: false };
  }

  /* ---------------- 初めて保存したときの、ルナからのお知らせ ----------------
     ・人物・服・合成した写真を、この端末で初めて保存したときに1回だけ出す。
       （ルナの案内所・カメラ・背景削除・クローゼット・合成、どこから保存しても、ここを通る）
     ・伝えること：通常モードで開くこと（プライベートモードなどでは、保存した写真が消えることがある）。
     ・「わかった」を押すまで、この端末では次も出す。押したら、もう出さない。
       保存のすぐあとに画面が移る場合（カメラなど）は、次に開いた画面で出す。
     ・覚えるのは端末のブラウザごと（localStorage）。プライベートでは閉じると忘れるので、
       次に使ったときも、もう一度出る（そのほうが伝わる）。
     ・お知らせの表示に失敗しても、保存そのものには一切影響させない。 */

  const FirstSaveNotice = (function () {
    const DONE_KEY = "mirrorFirstSaveNoticeDone";
    const PENDING_KEY = "mirrorFirstSaveNoticePending";
    let doneInPage = false; // localStorage が使えない環境でも、同じ画面で何度も出さない
    let overlay = null;

    function read(key) {
      try { return root.localStorage.getItem(key); } catch (e) { return null; }
    }
    function write(key, value) {
      try {
        if (value === null) root.localStorage.removeItem(key);
        else root.localStorage.setItem(key, value);
      } catch (e) { /* 覚えられなくても続ける */ }
    }
    function isDone() {
      return doneInPage || read(DONE_KEY) === "1";
    }

    const CSS =
      ".mfsOverlay{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;" +
      "padding:16px;box-sizing:border-box;background:rgba(20,16,40,.45);-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px)}" +
      ".mfsBox{width:min(360px,100%);box-sizing:border-box;padding:20px 20px 18px;border-radius:20px;" +
      "border:2px solid rgba(255,255,255,.8);background:rgba(255,255,255,.95);box-shadow:0 16px 40px rgba(0,0,0,.25);" +
      "color:#3e3550;text-align:center;font-family:system-ui,-apple-system,\"Hiragino Sans\",\"Noto Sans JP\",sans-serif}" +
      ".mfsLuna{display:block;width:84px;height:84px;margin:0 auto 8px;border-radius:50%;object-fit:cover;object-position:top;" +
      "border:2px solid #b9d9ff;background:#eaf3ff}" +
      ".mfsTitle{margin:0 0 10px;font-size:16px;font-weight:800;color:#3a6fd8;letter-spacing:.04em}" +
      ".mfsText{margin:0 0 8px;font-size:14px;line-height:1.7;text-align:left}" +
      ".mfsText strong{color:#d0306f}" +
      ".mfsOk{display:block;width:100%;min-height:46px;margin-top:14px;border:0;border-radius:23px;background:#3a6fd8;" +
      "color:#fff;font-size:15px;font-weight:800;letter-spacing:.06em;cursor:pointer;font-family:inherit;-webkit-tap-highlight-color:transparent}" +
      ".mfsOk:focus-visible{outline:3px solid #7cc8ff;outline-offset:2px}";

    function show() {
      if (overlay || isDone() || !root.document || !document.body) return;
      if (!document.getElementById("mfsStyle")) {
        const style = document.createElement("style");
        style.id = "mfsStyle";
        style.textContent = CSS;
        (document.head || document.documentElement).appendChild(style);
      }
      overlay = document.createElement("div");
      overlay.className = "mfsOverlay";
      overlay.innerHTML =
        '<div class="mfsBox" role="dialog" aria-modal="true" aria-labelledby="mfsTitle">' +
          '<img class="mfsLuna" src="/static/images/calot.png" alt="ルナ">' +
          '<p class="mfsTitle" id="mfsTitle">写真を保存したよ！</p>' +
          '<p class="mfsText">iPhone・Android・パソコンでは、<strong>通常モード</strong>でミラーを開いてね！</p>' +
          '<p class="mfsText">プライベートモードなど、通常とは違うモードで使うと、保存した写真が消えちゃうことがあるよ！</p>' +
          '<button type="button" class="mfsOk">わかった</button>' +
        '</div>';
      document.body.appendChild(overlay);
      const ok = overlay.querySelector(".mfsOk");
      ok.addEventListener("click", function () {
        doneInPage = true;
        write(DONE_KEY, "1");
        write(PENDING_KEY, null);
        if (overlay && overlay.parentNode) overlay.parentNode.removeChild(overlay);
        overlay = null;
      });
      try { ok.focus(); } catch (e) { /* noop */ }
    }

    function onSaved() {
      try {
        if (isDone()) return;
        write(PENDING_KEY, "1"); // すぐ画面が移っても、次の画面で出せるようにしておく
        setTimeout(function () { try { show(); } catch (e) { /* noop */ } }, 300);
      } catch (e) { /* 保存には影響させない */ }
    }

    // 前の画面で保存して、お知らせを見る前に画面が移っていたら、この画面で出す
    function showPendingOnLoad() {
      try {
        if (read(PENDING_KEY) !== "1" || isDone()) return;
        setTimeout(function () { try { show(); } catch (e) { /* noop */ } }, 600);
      } catch (e) { /* noop */ }
    }
    if (root.document) {
      if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", showPendingOnLoad);
      else showPendingOnLoad();
    }

    return { onSaved };
  })();

  root.MirrorStorageV2 = {
    TYPES: TYPES.slice(),
    ALBUM_FREE_LIMIT,
    FREE_LIMITS,
    registerPerson: (dataUrl, extra) => register("person", dataUrl, extra),
    registerOutfit: (dataUrl, extra) => register("outfit", dataUrl, extra),
    registerComposite: (dataUrl, extra) => register("composite", dataUrl, extra),
    registerAlbum: (dataUrl, extra) => register("album", dataUrl, extra),
    addCompositeToAlbum,
    list,
    get,
    remove,
    getForSynthesis,
    closet: {
      SEASONS: CLOSET_SEASONS.slice(),
      SLOTS: CLOSET_SLOTS,
      get: closetGet,
      ids: closetIds,
      setSlot: closetSetSlot,
      clearSlot: closetClearSlot
    }
  };
})(typeof window !== "undefined" ? window : globalThis);
