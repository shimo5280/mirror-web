/* ============================================================
   handoff.js — アプリへの引き継ぎファイルを作る（/handoff の画面）
   ------------------------------------------------------------
   ・この端末の MirrorStorageV2 から、ログイン中の会員の写真を読み取り、
     1つの暗号化ファイル（.mirror）にまとめてダウンロードさせる。
   ・読み取るだけ。保存データの追加・変更・削除は一切しない。
   ・写真はサーバーへ送らない（通信は、持ち主の確認 /api/storage-owner だけ）。
   ・暗号化：引き継ぎコード（12文字）から PBKDF2-SHA256 で鍵を作り、AES-GCM-256 で暗号化。
   ・ファイル形式の詳細は「引き継ぎファイル形式 v1」の資料を参照。
     ここを変えるときは、アプリ側の読み込みと資料も一緒に直すこと。
   ============================================================ */

(function () {
  "use strict";

  const S = window.MirrorStorageV2;

  /* ---------- 形式の決まりごと（資料と同じ値） ---------- */
  const MAGIC = "MIRRORHF";                  // ファイル先頭の8バイト
  const FORMAT = "mirror-handoff";
  const VERSION = 1;
  const PBKDF2_ITERATIONS = 600000;
  const SALT_BYTES = 16;
  const IV_PREFIX_BYTES = 8;                 // IV(12バイト) = 乱数8バイト + 番号4バイト
  const CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"; // Crockford base32（I L O U なし）
  const CODE_LENGTH = 12;
  const TYPE_ORDER = ["person", "outfit", "composite", "album"];

  const enc = new TextEncoder();
  const $ = (id) => document.getElementById(id);

  /* ---------- 小さな道具 ---------- */

  function randomBytes(n) {
    const b = new Uint8Array(n);
    crypto.getRandomValues(b);
    return b;
  }

  function toBase64(bytes) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(s);
  }

  function toHex(buf) {
    return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function uint32BE(n) {
    const b = new Uint8Array(4);
    new DataView(b.buffer).setUint32(0, n, false);
    return b;
  }

  /** 12文字のコードを作る（約60ビットの乱数） */
  function makeCode() {
    const b = randomBytes(CODE_LENGTH);
    let code = "";
    for (let i = 0; i < CODE_LENGTH; i++) code += CODE_ALPHABET[b[i] & 31];
    return code;
  }

  /** 見せるときは 4文字ずつ区切る（XXXX-XXXX-XXXX） */
  function formatCode(code) {
    return code.match(/.{1,4}/g).join("-");
  }

  /** 鍵を作る前のコードの整え方（アプリ側も同じにする）：
      大文字にする → 英数字以外を消す → O は 0、I と L は 1 に読み替える */
  function normalizeCode(input) {
    return String(input).toUpperCase().replace(/[^0-9A-Z]/g, "")
      .replace(/O/g, "0").replace(/[IL]/g, "1");
  }

  /** dataUrl（または画像URL）から、画像のバイト列と形式を取り出す */
  async function imageBytes(dataUrl) {
    if (dataUrl.startsWith("data:")) {
      const comma = dataUrl.indexOf(",");
      const head = dataUrl.slice(5, comma);
      const body = dataUrl.slice(comma + 1);
      const mime = head.split(";")[0] || "application/octet-stream";
      let bytes;
      if (/;base64/i.test(head)) {
        const bin = atob(body);
        bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      } else {
        bytes = enc.encode(decodeURIComponent(body));
      }
      return { bytes, mime };
    }
    // 画像URLで保存されているもの：読み込めたらその中身を入れる
    const res = await fetch(dataUrl);
    if (!res.ok) throw new Error("HTTP " + res.status);
    const blob = await res.blob();
    return { bytes: new Uint8Array(await blob.arrayBuffer()), mime: blob.type || "application/octet-stream" };
  }

  async function getOwnerKey() {
    const res = await fetch("/api/storage-owner", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return null;
    const data = await res.json();
    return data && data.ownerKey ? data.ownerKey : null;
  }

  /* ---------- ファイルを組み立てる ---------- */

  /**
   * @param {string[]} types  入れる種類
   * @param {(text:string)=>void} onProgress
   * @returns {Promise<{blob:Blob, code:string, skipped:Array, counts:Object}>}
   */
  async function buildHandoff(types, onProgress) {
    const ownerKey = await getOwnerKey();
    if (!ownerKey) throw new Error("ログインしていないため、ファイルを作れません。ログインしてからお試しください。");

    // 1) 写真を集める（古い順。種類の順番は TYPE_ORDER）
    const assets = [];
    for (const type of TYPE_ORDER) {
      if (!types.includes(type)) continue;
      const items = await S.list({ type });
      items.sort((a, b) => (a.createdAt || "").localeCompare(b.createdAt || ""));
      assets.push(...items);
    }

    // 2) 画像のバイト列に直す（読めないものは飛ばして、あとで知らせる）
    const entries = [];
    const skipped = [];
    for (let i = 0; i < assets.length; i++) {
      const a = assets[i];
      onProgress("写真を読み込んでいます（" + (i + 1) + " / " + assets.length + "）");
      try {
        const { bytes, mime } = await imageBytes(a.dataUrl);
        const sha256 = toHex(await crypto.subtle.digest("SHA-256", bytes));
        entries.push({ asset: a, bytes, mime, sha256 });
      } catch (e) {
        skipped.push({ id: a.id, type: a.type, reason: "画像を読み込めませんでした" });
      }
    }

    // 3) 目録（manifest）を作る。アルバムの写真が、入れた合成済みと同じ画像なら、中身は入れずに参照だけにする
    const byId = new Map(entries.map((e) => [e.asset.id, e]));
    const items = [];
    const payloads = []; // 暗号化して入れる画像（順番 = record 1, 2, 3 …）
    for (const e of entries) {
      const a = e.asset;
      const item = {
        id: a.id,
        type: a.type,
        createdAt: a.createdAt || null,
        mime: e.mime,
        size: e.bytes.length,
        sha256: e.sha256
      };
      if (a.label) item.label = a.label;
      if (a.sourceId) item.sourceId = a.sourceId;
      const src = a.type === "album" && a.sourceId ? byId.get(a.sourceId) : null;
      if (src && src.asset.type === "composite" && src.sha256 === e.sha256 && src.bytes.length === e.bytes.length) {
        item.record = null;
        item.sameImageAs = a.sourceId;
      } else {
        payloads.push(e.bytes);
        item.record = payloads.length;
      }
      items.push(item);
    }

    const counts = {};
    TYPE_ORDER.forEach((t) => { counts[t] = items.filter((it) => it.type === t).length; });

    const manifest = {
      source: { app: "mirror-web", origin: location.origin },
      owner: ownerKey,
      createdAt: new Date().toISOString(),
      types: types.slice(),
      counts,
      items
    };
    if (types.includes("outfit")) {
      // クローゼットの並び（服の画像IDだけ）。ファイルに入っていない画像のIDは null にする
      const ids = await S.closet.ids();
      const seasons = {};
      Object.keys(ids).forEach((season) => {
        seasons[season] = ids[season].map((id) => (id && byId.has(id) && byId.get(id).asset.type === "outfit" ? id : null));
      });
      manifest.closet = { seasons };
    }
    if (skipped.length) manifest.skipped = skipped;

    // 4) 鍵を作る
    onProgress("暗号化の準備をしています…");
    const code = makeCode();
    const salt = randomBytes(SALT_BYTES);
    const ivPrefix = randomBytes(IV_PREFIX_BYTES);
    const baseKey = await crypto.subtle.importKey("raw", enc.encode(normalizeCode(code)), "PBKDF2", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey(
      { name: "PBKDF2", hash: "SHA-256", salt, iterations: PBKDF2_ITERATIONS },
      baseKey, { name: "AES-GCM", length: 256 }, false, ["encrypt"]
    );

    // 5) ヘッダー（暗号化しない。改ざん検知のため、各レコードの AAD にこのバイト列を使う）
    const header = {
      format: FORMAT,
      version: VERSION,
      createdAt: manifest.createdAt,
      kdf: { name: "PBKDF2", hash: "SHA-256", iterations: PBKDF2_ITERATIONS, salt: toBase64(salt) },
      cipher: { name: "AES-GCM", keyLength: 256, ivPrefix: toBase64(ivPrefix), tagLength: 128 },
      records: 1 + payloads.length
    };
    const headerBytes = enc.encode(JSON.stringify(header));

    async function seal(index, plain) {
      const iv = new Uint8Array(12);
      iv.set(ivPrefix, 0);
      iv.set(uint32BE(index), 8);
      const ct = new Uint8Array(await crypto.subtle.encrypt(
        { name: "AES-GCM", iv, additionalData: headerBytes, tagLength: 128 }, key, plain
      ));
      return [uint32BE(ct.length), ct];
    }

    // 6) 並べる：MAGIC / ヘッダー長 / ヘッダー / [長さ + 暗号文] × records
    const parts = [enc.encode(MAGIC), uint32BE(headerBytes.length), headerBytes];
    parts.push(...await seal(0, enc.encode(JSON.stringify(manifest))));
    for (let i = 0; i < payloads.length; i++) {
      onProgress("暗号化しています（" + (i + 1) + " / " + payloads.length + "）");
      parts.push(...await seal(i + 1, payloads[i]));
      payloads[i] = null; // 使い終わった画像はすぐ手放す（メモリ節約）
    }

    return {
      blob: new Blob(parts, { type: "application/octet-stream" }),
      code,
      skipped,
      counts
    };
  }

  /* ---------- 画面 ---------- */

  function fileName() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    return "mirror-handoff-" + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) +
      "-" + p(d.getHours()) + p(d.getMinutes()) + ".mirror";
  }

  function formatSize(n) {
    if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + "MB";
    return Math.max(1, Math.round(n / 1024)) + "KB";
  }

  async function showCounts() {
    const makeBtn = $("hoMakeBtn");
    try {
      let total = 0;
      for (const type of TYPE_ORDER) {
        const n = (await S.list({ type })).length;
        total += n;
        const el = document.querySelector('[data-count="' + type + '"]');
        if (el) el.textContent = n + "枚";
      }
      if (total === 0) {
        $("hoProgress").textContent = "この端末には、引き継げる写真がまだありません。";
      } else {
        makeBtn.disabled = false;
      }
    } catch (e) {
      $("hoProgress").textContent = (e && e.message) || "写真の一覧を読み込めませんでした。";
    }
  }

  function selectedTypes() {
    return Array.from(document.querySelectorAll("#hoTypes input[data-type]"))
      .filter((c) => c.checked).map((c) => c.dataset.type);
  }

  let objectUrl = null;

  async function onMake() {
    const types = selectedTypes();
    const progress = $("hoProgress");
    if (!types.length) { progress.textContent = "引き継ぐ写真の種類を1つ以上選んでください。"; return; }

    const makeBtn = $("hoMakeBtn");
    makeBtn.disabled = true;
    document.querySelectorAll("#hoTypes input").forEach((c) => { c.disabled = true; });
    try {
      const result = await buildHandoff(types, (t) => { progress.textContent = t; });
      const name = fileName();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = URL.createObjectURL(result.blob);

      $("hoCode").textContent = formatCode(result.code);
      $("hoFileName").textContent = name + "（" + formatSize(result.blob.size) + "）";
      const dl = $("hoDownload");
      dl.href = objectUrl;
      dl.download = name;

      // スマホの「共有」でファイルを送れるなら、そのボタンも出す
      const shareBtn = $("hoShareBtn");
      try {
        const file = new File([result.blob], name, { type: "application/octet-stream" });
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          shareBtn.hidden = false;
          shareBtn.onclick = () => navigator.share({ files: [file], title: "ミラー 引き継ぎファイル" }).catch(() => {});
        }
      } catch (e) { /* 共有できない端末では出さない */ }

      if (result.skipped.length) {
        const sk = $("hoSkipped");
        sk.hidden = false;
        sk.textContent = "読み込めなかった写真が " + result.skipped.length + " 枚あったため、ファイルに入れていません（Web版の写真はそのままです）。";
      }

      progress.textContent = "";
      $("hoStepSelect").hidden = true;
      $("hoStepDone").hidden = false;
      window.scrollTo(0, 0);
    } catch (e) {
      progress.textContent = (e && e.message) || "ファイルを作れませんでした。もう一度お試しください。";
      makeBtn.disabled = false;
      document.querySelectorAll("#hoTypes input").forEach((c) => { c.disabled = false; });
    }
  }

  async function onCopy() {
    const text = $("hoCode").textContent;
    const btn = $("hoCopyBtn");
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "コピーしました";
    } catch (e) {
      btn.textContent = "コピーできませんでした（メモしてください）";
    }
    setTimeout(() => { btn.textContent = "コードをコピー"; }, 2500);
  }

  function setupBack() {
    const back = $("hoBack");
    if (!back) return;
    let sameOrigin = false;
    try { sameOrigin = !!document.referrer && new URL(document.referrer).origin === location.origin; } catch (e) {}
    if (sameOrigin && history.length > 1) {
      back.addEventListener("click", (ev) => { ev.preventDefault(); history.back(); });
    }
  }

  // テスト・アプリ側資料の確認用に、組み立て処理だけ外から呼べるようにしておく
  window.MirrorHandoff = { buildHandoff, normalizeCode, formatCode };

  document.addEventListener("DOMContentLoaded", () => {
    if (!$("handoffApp")) return;
    setupBack();
    $("hoMakeBtn").addEventListener("click", onMake);
    $("hoCopyBtn").addEventListener("click", onCopy);
    if (!window.crypto || !crypto.subtle) {
      $("hoProgress").textContent = "このブラウザでは暗号化が使えないため、ファイルを作れません。";
      return;
    }
    showCounts();
  });
})();
