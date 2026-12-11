/* ============================================================
   mirror-shared.js
   ------------------------------------------------------------
   ミラーの各アプリ（ストレージ画面、背景透明化アプリ、今後追加する
   各アプリ）が共通で読み込む「データ層」。

   これまでは Claude のアーティファクト専用API（window.storage）を
   使っていたが、実際にFlaskサイトへ配置すると window.storage は
   存在しない。そこで、ブラウザ標準の IndexedDB を使い、同一オリジン
   内のどのページからでも同じデータへアクセスできるようにした。

   ・ストレージ画面（/storage）
   ・背景透明化アプリ（/bg-remove）
   ・今後追加するアプリ

   はすべてこのファイルを <script src="mirror-shared.js"></script>
   で読み込むだけで、window.MirrorStorage / window.MirrorAppRegistry /
   window.MirrorTransfer をそのまま使える。

   公開しているAPIの形は、以前の window.storage 実装のときと
   互換になるようにしてある（呼び出し側の書き方は変えなくてよい）。
   ============================================================ */

(function () {
  "use strict";

  const DB_NAME = "MirrorDB";
  // 2: クローゼットの記録（closet）を追加。既存の images / apps はそのまま残る
  const DB_VERSION = 2;
  const STORE_IMAGES = "images";
  const STORE_APPS = "apps";
  const STORE_CLOSET = "closet";

  /* ---------------- IndexedDB 基盤 ---------------- */

  let dbPromise = null;

  function openDB() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains(STORE_IMAGES)) {
          db.createObjectStore(STORE_IMAGES, { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains(STORE_APPS)) {
          db.createObjectStore(STORE_APPS, { keyPath: "appId" });
        }
        if (!db.objectStoreNames.contains(STORE_CLOSET)) {
          db.createObjectStore(STORE_CLOSET, { keyPath: "ownerKey" });
        }
      };
      req.onsuccess = () => {
        const db = req.result;
        // 別のタブで新しいバージョンに更新されるときは、このタブの接続を閉じて更新を妨げない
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

  /* ---------------- ログイン中の会員（データの持ち主） ----------------
     画像とクローゼットは「ログイン中の会員ID」をキーにして保存・取得する。
     会員IDはサーバー（/api/storage-owner）に問い合わせる（画面やURLから受け取った値は使わない）。
     今は端末の中（IndexedDB）に保存しているが、キーが会員IDなので、
     将来サーバー側の保存へ移すときも「会員IDでその会員のデータを取り出す」形のまま移せる。 */

  let ownerPromise = null;

  function fetchOwnerKey() {
    return fetch("/api/storage-owner", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => (data && data.ownerKey ? String(data.ownerKey) : null))
      .catch(() => null);
  }

  /** ログイン中の会員のキー（例: "user:1"）。ログインしていなければ null */
  function getOwnerKey() {
    if (!ownerPromise) {
      ownerPromise = fetchOwnerKey().then((key) => {
        if (!key) ownerPromise = null; // ログインしていない: 次の呼び出しで確認し直す
        return key;
      });
    }
    return ownerPromise;
  }

  async function requireOwnerKey() {
    const key = await getOwnerKey();
    if (!key) throw new Error("ログインしていないため、ストレージを使えません。ログインしてからお試しください。");
    return key;
  }

  /* 会員の区別がない既存の画像（この機能より前に保存したもの）は、
     この端末で最初にストレージを使った会員のものにする（一度だけ・削除はしない） */
  let claimedFor = null;
  async function claimUnownedImages(ownerKey) {
    if (claimedFor === ownerKey) return;
    const all = await idbGetAll(STORE_IMAGES);
    for (const item of all) {
      if (!item.ownerKey) {
        item.ownerKey = ownerKey;
        await idbPut(STORE_IMAGES, item);
      }
    }
    claimedFor = ownerKey;
  }

  /** ログイン中の会員の画像だけ（ほかの会員の画像は含めない） */
  async function ownImages() {
    const ownerKey = await requireOwnerKey();
    await claimUnownedImages(ownerKey);
    const all = await idbGetAll(STORE_IMAGES);
    return { ownerKey, items: all.filter((i) => i.ownerKey === ownerKey), all };
  }

  /* ---------------- 画像データモデル（従来と同じ） ---------------- */

  function makeId() {
    return "img_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
  }

  function normalizeItem(input) {
    const now = new Date().toISOString();
    return {
      id: input.id || makeId(),
      type: input.type === "clothing" ? "clothing" : "person",
      owner: input.owner || "",
      status: input.status === "processed" ? "processed" : "original",
      processedBy: input.processedBy || null,
      sourceApp: input.sourceApp || "storage-upload",
      // どの画像から加工されたか（任意・拡張フィールド）。
      // 無ければ従来通り undefined のまま保存される。
      sourceImageId: input.sourceImageId || null,
      label: input.label || "",
      note: input.note || "",
      dataUrl: input.dataUrl,
      // 持ち主（ログイン中の会員のキー）。保存時に必ずログイン中の会員で上書きする
      ownerKey: input.ownerKey || null,
      createdAt: input.createdAt || now,
      updatedAt: now
    };
  }

  async function storageList(filter) {
    let { items } = await ownImages();
    if (filter) {
      if (filter.type) items = items.filter((i) => i.type === filter.type);
      if (filter.status) items = items.filter((i) => i.status === filter.status);
      if (filter.owner) items = items.filter((i) => i.owner === filter.owner);
    }
    items.sort((a, b) => (b.updatedAt || "").localeCompare(a.updatedAt || ""));
    return items;
  }

  async function storageGet(id) {
    const ownerKey = await requireOwnerKey();
    await claimUnownedImages(ownerKey);
    const item = await idbGet(STORE_IMAGES, id);
    // ほかの会員の画像は「ない」ものとして扱う
    return item && item.ownerKey === ownerKey ? item : null;
  }

  async function storageSave(payload) {
    const { ownerKey, all } = await ownImages();
    const input = Object.assign({}, payload, { ownerKey });
    // ほかの会員の画像と同じIDは使わない（上書きしない）
    if (input.id && all.some((i) => i.id === input.id && i.ownerKey !== ownerKey)) input.id = makeId();
    const item = normalizeItem(input);
    await idbPut(STORE_IMAGES, item);
    return item;
  }

  async function storageUpdate(id, patch) {
    const current = await storageGet(id);
    if (!current) return null;
    const updated = normalizeItem(Object.assign({}, current, patch, { id, ownerKey: current.ownerKey }));
    await idbPut(STORE_IMAGES, updated);
    return updated;
  }

  async function storageRemove(id) {
    const current = await storageGet(id);
    if (!current) return false;
    await idbDelete(STORE_IMAGES, id);
    // クローゼットに登録していた枠は空にする（画像本体は消えたため）
    await closetForget(current.ownerKey, [id]);
    return true;
  }

  window.MirrorStorage = {
    list: storageList,
    get: storageGet,
    save: storageSave,
    update: storageUpdate,
    remove: storageRemove
  };

  /* ---------------- 接続アプリ管理（従来と同じデータ構造） ---------------- */

  function makeAppId() {
    return "app_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 6);
  }

  function normalizeApp(input, existingCount) {
    const now = new Date().toISOString();
    const acceptedTypes =
      Array.isArray(input.acceptedTypes) && input.acceptedTypes.length
        ? input.acceptedTypes.filter((t) => t === "person" || t === "clothing")
        : ["person", "clothing"];
    const acceptedStatus =
      Array.isArray(input.acceptedStatus) && input.acceptedStatus.length
        ? input.acceptedStatus.filter((s) => s === "original" || s === "processed")
        : ["original", "processed"];
    return {
      appId: input.appId || makeAppId(),
      appName: (input.appName || "").trim() || "名称未設定アプリ",
      appIcon: (input.appIcon || "").trim(),
      appUrl: (input.appUrl || "").trim(),
      description: (input.description || "").trim(),
      enabled: input.enabled !== undefined ? !!input.enabled : true,
      sortOrder:
        input.sortOrder !== undefined && input.sortOrder !== null
          ? input.sortOrder
          : (existingCount || 0) * 10,
      acceptedTypes,
      acceptedStatus,
      outputStatus: input.outputStatus === "original" ? "original" : "processed",
      canReceive: input.canReceive !== undefined ? !!input.canReceive : true,
      canReturn: input.canReturn !== undefined ? !!input.canReturn : true,
      // ここから下：疑似スマホのホーム画面にも表示するかどうか。
      // ストレージの管理画面だけでアプリ登録が完結するように、
      // ホーム画面用の情報もこの同じレコードに持たせる。
      showOnHome: input.showOnHome !== undefined ? !!input.showOnHome : false,
      homeArea: input.homeArea === "system" ? "system" : "main",
      homeOrder:
        input.homeOrder !== undefined && input.homeOrder !== null ? input.homeOrder : 0,
      createdAt: input.createdAt || now,
      updatedAt: now
    };
  }

  async function appList(filter) {
    let apps = await idbGetAll(STORE_APPS);
    if (filter && filter.enabledOnly) apps = apps.filter((a) => a.enabled);
    apps.sort((a, b) => (a.sortOrder || 0) - (b.sortOrder || 0));
    return apps;
  }

  async function appGet(appId) {
    return idbGet(STORE_APPS, appId);
  }

  async function appEligibleFor(images) {
    const apps = await appList({ enabledOnly: true });
    return apps.filter((app) => {
      if (!app.canReceive) return false;
      return images.every(
        (im) => app.acceptedTypes.includes(im.type) && app.acceptedStatus.includes(im.status)
      );
    });
  }

  async function appAdminSave(payload) {
    const existingCount = (await idbGetAll(STORE_APPS)).length;
    let current = null;
    if (payload.appId) current = await appGet(payload.appId);
    const merged = normalizeApp(
      Object.assign({}, current || {}, payload, {
        createdAt: current ? current.createdAt : undefined
      }),
      existingCount
    );
    await idbPut(STORE_APPS, merged);
    return merged;
  }

  async function appAdminRemove(appId) {
    await idbDelete(STORE_APPS, appId);
    return true;
  }

  // 初回だけ、代表的なアプリを自動登録しておく（無ければ作る／あれば何もしない）。
  // ストレージ画面の初期化時に一度だけ呼ぶ想定。
  async function ensureDefaultApps(defaults) {
    const existing = await idbGetAll(STORE_APPS);
    const existingIds = new Set(existing.map((a) => a.appId));
    const toCreate = (defaults || []).filter((d) => !existingIds.has(d.appId));
    for (const def of toCreate) {
      const app = normalizeApp(def, existing.length);
      await idbPut(STORE_APPS, app);
    }
    return toCreate.length;
  }

  window.MirrorAppRegistry = {
    list: appList,
    get: appGet,
    eligibleFor: appEligibleFor,
    adminSave: appAdminSave,
    adminRemove: appAdminRemove,
    ensureDefaults: ensureDefaultApps
  };

  /* ---------------- クローゼット（季節5つ × 5枠） ----------------
     会員ごとに、各季節の5枠へ「ストレージの画像のID」だけを記録する（画像本体はコピーしない）。
     季節のキーは部屋のクローゼット（room.js の closetData）と同じ。 */

  const CLOSET_SEASONS = ["spring", "summer", "autumn", "winter", "cosplay"];
  const CLOSET_SLOTS = 5;

  function emptySeasons() {
    const seasons = {};
    CLOSET_SEASONS.forEach((season) => {
      seasons[season] = new Array(CLOSET_SLOTS).fill(null);
    });
    return seasons;
  }

  function normalizeCloset(ownerKey, record) {
    const seasons = emptySeasons();
    const saved = record && record.seasons ? record.seasons : {};
    CLOSET_SEASONS.forEach((season) => {
      const slots = Array.isArray(saved[season]) ? saved[season] : [];
      for (let i = 0; i < CLOSET_SLOTS; i++) seasons[season][i] = typeof slots[i] === "string" && slots[i] ? slots[i] : null;
    });
    return { ownerKey, seasons, updatedAt: (record && record.updatedAt) || null };
  }

  function checkSlot(season, slot) {
    if (!CLOSET_SEASONS.includes(season)) throw new Error("季節の指定が正しくありません");
    if (!Number.isInteger(slot) || slot < 0 || slot >= CLOSET_SLOTS) throw new Error("枠の指定が正しくありません");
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

  /** ログイン中の会員のクローゼット。ストレージに無くなった画像の枠は空にして返す（記録も空にする） */
  async function closetGet() {
    const { ownerKey, items } = await ownImages();
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    const byId = new Map(items.map((i) => [i.id, i]));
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

  /** 枠に画像を登録する（ログイン中の会員の「服」の画像だけ） */
  async function closetSetSlot(season, slot, imageId) {
    checkSlot(season, slot);
    const image = await storageGet(imageId);
    if (!image) throw new Error("ストレージに画像が見つかりません");
    if (image.type !== "clothing") throw new Error("クローゼットには「服」の画像だけを登録できます");
    const record = normalizeCloset(image.ownerKey, await idbGet(STORE_CLOSET, image.ownerKey));
    record.seasons[season][slot] = image.id;
    await closetPut(record);
    return image;
  }

  /** 枠を空にする（ストレージの画像は削除しない） */
  async function closetClearSlot(season, slot) {
    checkSlot(season, slot);
    const ownerKey = await requireOwnerKey();
    const record = normalizeCloset(ownerKey, await idbGet(STORE_CLOSET, ownerKey));
    record.seasons[season][slot] = null;
    await closetPut(record);
    return true;
  }

  window.MirrorCloset = {
    SEASONS: CLOSET_SEASONS.slice(),
    SLOTS: CLOSET_SLOTS,
    get: closetGet,
    setSlot: closetSetSlot,
    clearSlot: closetClearSlot
  };

  /* ---------------- データ移行（従来と同じ形式） ---------------- */

  const TRANSFER_FORMAT = "mirror-storage-transfer";
  const TRANSFER_VERSION = 1;

  function validateTransferData(data) {
    const errors = [];
    if (!data || typeof data !== "object") {
      errors.push("データがオブジェクトではありません");
      return { valid: false, errors };
    }
    if (data.format !== TRANSFER_FORMAT) errors.push(`formatが不正です（"${TRANSFER_FORMAT}" を想定）`);
    if (typeof data.version !== "number") errors.push("versionが数値ではありません");
    if (!Array.isArray(data.images)) errors.push("imagesが配列ではありません");
    return { valid: errors.length === 0, errors };
  }

  async function transferExport(filter) {
    const items = await storageList(filter);
    return {
      format: TRANSFER_FORMAT,
      version: TRANSFER_VERSION,
      exportedAt: new Date().toISOString(),
      itemCount: items.length,
      images: items.map((it) => ({
        id: it.id,
        type: it.type,
        owner: it.owner,
        status: it.status,
        processedBy: it.processedBy,
        sourceApp: it.sourceApp,
        sourceImageId: it.sourceImageId,
        label: it.label,
        note: it.note,
        dataUrl: it.dataUrl,
        createdAt: it.createdAt,
        updatedAt: it.updatedAt
      }))
    };
  }

  async function transferImport(data, options) {
    options = options || {};
    const onDuplicate = options.onDuplicate === "new-id" ? "new-id" : "skip";

    let payload = data;
    if (typeof payload === "string") {
      try {
        payload = JSON.parse(payload);
      } catch (e) {
        return { success: false, errors: ["JSONの解析に失敗しました"], added: 0, skipped: 0, replaced: 0 };
      }
    }

    const check = validateTransferData(payload);
    if (!check.valid) {
      return { success: false, errors: check.errors, added: 0, skipped: 0, replaced: 0 };
    }

    const { ownerKey, items: ownExisting, all: existing } = await ownImages();
    const existingIds = new Set(ownExisting.map((i) => i.id));
    // ほかの会員の画像のIDとは重ねない（ほかの会員の画像を上書き・スキップしない）
    const othersIds = new Set(existing.filter((i) => i.ownerKey !== ownerKey).map((i) => i.id));
    let added = 0,
      skipped = 0,
      replaced = 0;
    const errors = [];

    for (const raw of payload.images) {
      const looksValid =
        raw &&
        typeof raw === "object" &&
        typeof raw.dataUrl === "string" &&
        (raw.type === "person" || raw.type === "clothing");
      if (!looksValid) {
        skipped++;
        errors.push(`不正な画像データをスキップしました（id: ${raw && raw.id ? String(raw.id) : "不明"}）`);
        continue;
      }

      let targetId = raw.id;
      if (targetId && othersIds.has(targetId)) {
        targetId = makeId();
        added++;
      } else if (targetId && existingIds.has(targetId)) {
        if (onDuplicate === "skip") {
          skipped++;
          continue;
        }
        targetId = makeId();
        replaced++;
      } else {
        added++;
      }

      const item = normalizeItem(Object.assign({}, raw, { id: targetId, ownerKey }));
      item.createdAt = raw.createdAt || item.createdAt;
      item.updatedAt = raw.updatedAt || item.updatedAt;

      existingIds.add(item.id);
      await idbPut(STORE_IMAGES, item);
    }

    return { success: true, added, skipped, replaced, errors };
  }

  window.MirrorTransfer = {
    exportData: transferExport,
    importData: transferImport,
    validateData: validateTransferData
  };
})();
