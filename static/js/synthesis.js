const homeBtn = document.getElementById("homeBtn");
homeBtn.addEventListener("click", () => {
  // HOMEでは作業状態を消さない（再開できるよう、最後の操作の時刻だけ更新して戻る）
  synthWork.touch();
  window.location.href = "/smartphone";
});


const simpleBtn = document.getElementById("simpleBtn");
const normalBtn = document.getElementById("normalBtn");
const selectArea = document.getElementById("selectArea");
const synthesisArea = document.getElementById("synthesisArea");

const profileCameraBtn = document.getElementById("profileCameraBtn");
const profileFileBtn = document.getElementById("profileFileBtn");
const profileCameraInput = document.getElementById("profileCameraInput");
const profilePhotoRow = document.getElementById("profilePhoto-row");
const profilePhotoLabel = profilePhotoRow.querySelector(".photoBtnLabel");

function hideProfileControls() {
  profilePhotoLabel.style.display = "none";
  profileCameraBtn.style.display = "none";
  profileFileBtn.style.display = "none";
}

function showProfileControls() {
  profilePhotoLabel.style.display = "";
  profileCameraBtn.style.display = "";
  profileFileBtn.style.display = "";
}

const outfitCountChoice = document.getElementById("outfitCountChoice");
const countOneBtn = document.getElementById("countOneBtn");
const countTwoBtn = document.getElementById("countTwoBtn");
const confirmBtn = document.getElementById("confirmBtn");

const outfitPhotoRow = document.getElementById("outfitPhoto-row");
const outfitFileBtn = document.getElementById("outfitFileBtn");
const outfit2FileBtn = document.getElementById("outfit2FileBtn");

// Canvasの役割は固定：1=人物 / 2=服1 / 3=服2
const canvas1 = document.getElementById("dressCanvas1");
const canvas2 = document.getElementById("dressCanvas2");
const canvas3 = document.getElementById("dressCanvas3");

const ctx1 = canvas1.getContext("2d");
const ctx2 = canvas2.getContext("2d");
const ctx3 = canvas3.getContext("2d");

const moveUpBtn = document.getElementById("moveUpBtn");
const moveDownBtn = document.getElementById("moveDownBtn");
const moveLeftBtn = document.getElementById("moveLeftBtn");
const moveRightBtn = document.getElementById("moveRightBtn");
const zoomInBtn = document.getElementById("zoomInBtn");
const zoomOutBtn = document.getElementById("zoomOutBtn");

const profileMoveBtn = document.getElementById("profileMoveBtn");
const outfitMoveBtn1 = document.getElementById("outfitMoveBtn1");
const outfitMoveBtn2 = document.getElementById("outfitMoveBtn2");

const saveBtn = document.getElementById("saveBtn");
const finalPreviewWrap = document.getElementById("finalPreviewWrap");
const finalPreviewImg = document.getElementById("finalPreviewImg");
const synehsisFrame = document.getElementById("synehsis-frame");
const canvasInteractionArea = document.querySelector(".canvasWrap");

/* =========================
   モード選択
========================= */

simpleBtn.addEventListener("click", () => {
  window.location.href = "/simple-synthesis";
});

normalBtn.addEventListener("click", () => {
  selectArea.style.display = "none";
  synthesisArea.classList.add("active");
});

/* =========================
   状態
========================= */

const ZOOM_STEP = 0.08;

const state = {
  person: null,
  outfit1: null,
  outfit2: null,
  activeTarget: "person",
  moveStep: 8,
  personLocked: false,
  outfitCount: null,
  outfitsLocked: false,
  // 新ストレージ(STEP3)：このSaveで新ストレージへcompositeとして
  // 保存できた場合の、その画像固有のID。保存できていなければnull。
  lastSavedCompositeId: null
};

function hasDirectManipulationTarget() {
  if (state.outfitsLocked) {
    return !!(
      state.person ||
      state.outfit1 ||
      state.outfit2
    );
  }

  return !!state[state.activeTarget];
}

function canManipulateDirectly() {
  return hasDirectManipulationTarget();
}

function updateDirectManipulationUi() {
  canvasInteractionArea.classList.toggle(
    "directManipulationEnabled",
    canManipulateDirectly()
  );
}

/* =========================
   Canvas共通
========================= */

function canvasFor(key) {
  if (key === "person") return canvas1;
  return key === "outfit1" ? canvas2 : canvas3;
}

function ctxFor(key) {
  if (key === "person") return ctx1;
  return key === "outfit1" ? ctx2 : ctx3;
}

function ensureCanvasSized(canvas) {
  if (
    canvas.width !== canvas.clientWidth ||
    canvas.height !== canvas.clientHeight
  ) {
    canvas.width = canvas.clientWidth;
    canvas.height = canvas.clientHeight;
  }
}

function fitToCanvasCentered(canvas, img) {
  ensureCanvasSized(canvas);

  const scale = Math.min(
    canvas.width / img.width,
    canvas.height / img.height
  );

  const width = img.width * scale;
  const height = img.height * scale;

  return {
    img,
    width,
    height,
    x: (canvas.width - width) / 2,
    y: (canvas.height - height) / 2
  };
}

function redrawTarget(key) {
  const canvas = canvasFor(key);
  const ctx = ctxFor(key);
  const item = state[key];

  ensureCanvasSized(canvas);

  ctx.clearRect(
    0,
    0,
    canvas.width,
    canvas.height
  );

  if (!item || !item.img) return;

  ctx.drawImage(
    item.img,
    item.x,
    item.y,
    item.width,
    item.height
  );

  // 服の確定後（2回目のOK以降）は、首元・襟元付近だけを
  // 自動でなじませる。ユーザー操作は一切不要で、服の移動・拡大縮小の
  // たびに再描画されるこの関数から毎回かけ直すことで、常に反映される。
  if (
    state.outfitsLocked &&
    (key === "outfit1" || key === "outfit2")
  ) {
    applyAutoNeckBlend(key, item);
  }
}

/* =========================
   首元・襟元の自動なじませ
   ------------------------------------------------------------
   服画像の最上部（襟・首元が人物と重なりやすい部分）だけを、
   ごく薄いグラデーションで自動的にフェードさせる。
   ユーザーが操作する消しゴムではなく、固定範囲・固定強さの
   自動処理のため、広い範囲を誤って消してしまうことはない。
========================= */

const NECK_BLEND_HEIGHT_RATIO = 0.06; // 服の高さに対して、上から何%をなじませるか
const NECK_BLEND_STRENGTH = 0.55; // なじませの最大強さ（0〜1）

function applyAutoNeckBlend(key, item) {
  const ctx = ctxFor(key);

  const blendHeight = Math.max(
    6,
    item.height * NECK_BLEND_HEIGHT_RATIO
  );

  ctx.save();

  ctx.beginPath();
  ctx.rect(
    item.x,
    item.y,
    item.width,
    blendHeight
  );
  ctx.clip();

  ctx.globalCompositeOperation = "destination-out";

  const grad = ctx.createLinearGradient(
    0,
    item.y,
    0,
    item.y + blendHeight
  );

  grad.addColorStop(
    0,
    `rgba(0,0,0,${NECK_BLEND_STRENGTH})`
  );
  grad.addColorStop(1, "rgba(0,0,0,0)");

  ctx.fillStyle = grad;

  ctx.fillRect(
    item.x,
    item.y,
    item.width,
    blendHeight
  );

  ctx.restore();
}

function loadImageElement(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();

    // 外部URL(Cloudinaryの共有画像など)を読み込んだ場合、
    // crossOriginを指定しないとcanvasが「汚染」され、
    // 後でtoDataURL()が失敗する(Save時に何も起きなくなる)ため必須。
    img.crossOrigin = "anonymous";

    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = src;
  });
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();

    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);

    reader.readAsDataURL(file);
  });
}

/* =========================
   ルナ往復用の進行保存
========================= */

const SESSION_KEY = "synthesisProgress";

/* =========================
   ミラールームから渡された服（V2の画像IDだけ）
   ------------------------------------------------------------
   ・/synthesis?outfit1Id=...&outfit2Id=... で渡される（outfit2Id は任意）
   ・画像本体は受け取らない。IDだけを一時的に預かり、人物を確定した時点で
     V2 から outfit として取り出して、服1・服2に入れる
   ・この経路のときだけ、「服は何枚ですか？」を飛ばす
   ・通常の合成画面から入った場合は、ここは何も働かない
========================= */

const ROOM_OUTFITS_KEY = "synthesisRoomOutfitIds";

// 「ミラールームから来た合成」の目印。服IDとは別に、作業が終わる（リセットされる）まで残す。
// 後でDressUp（ミラールーム経由の合成だけ完成後に出すボタン）を出すかどうかの判定に使う。
const FROM_ROOM_KEY = "synthesisFromMirrorRoom";

function isFromMirrorRoom() {
  try {
    return sessionStorage.getItem(FROM_ROOM_KEY) === "1";
  } catch (e) {
    return false;
  }
}

function clearFromMirrorRoom() {
  try {
    sessionStorage.removeItem(FROM_ROOM_KEY);
  } catch (e) {
    /* noop */
  }
}

window.isFromMirrorRoom = isFromMirrorRoom;

// DressUp：完成画像のID（V2のcomposite）だけをミラールームへ渡す。画像本体は渡さない。
const DRESSUP_KEY = "mirrorRoomDressUpCompositeId";

function captureRoomOutfitsFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const id1 = params.get("outfit1Id");
  let id2 = params.get("outfit2Id");

  if (!id1) return false;
  if (id2 === id1) id2 = null; // 同じ服は2枚にしない

  const ids = id2 ? [id1, id2] : [id1];

  try {
    // ミラールームから入った合成は、前回の作業状態を引き継がず最初から始める
    sessionStorage.removeItem(SESSION_KEY);
    sessionStorage.setItem(ROOM_OUTFITS_KEY, JSON.stringify(ids));
    sessionStorage.setItem(FROM_ROOM_KEY, "1");
  } catch (e) {
    console.error("synthesis.js: ミラールームから渡された服を保持できませんでした:", e);
    return false;
  }

  window.history.replaceState({}, "", window.location.pathname);
  return true;
}

function getRoomOutfitIds() {
  try {
    const raw = sessionStorage.getItem(ROOM_OUTFITS_KEY);
    if (!raw) return null;
    const ids = JSON.parse(raw);
    if (
      !Array.isArray(ids) ||
      ids.length < 1 ||
      ids.length > 2 ||
      !ids.every((id) => typeof id === "string" && id)
    ) {
      return null;
    }
    return ids;
  } catch (e) {
    return null;
  }
}

function clearRoomOutfitIds() {
  try {
    sessionStorage.removeItem(ROOM_OUTFITS_KEY);
  } catch (e) {
    /* noop */
  }
}

// ミラールームから来たときは、合成のモード選択（シンプル／ノーマル）を出さず、
// ノーマル合成をそのまま開く（「ノーマル」ボタンを押したときと同じ表示にする）
function openNormalSynthesisDirectly() {
  selectArea.style.display = "none";
  synthesisArea.classList.add("active");
}

// 預かっている服（待機中の服）のIDを、いまの順番のまま保存し直す
function setRoomOutfitQueue(ids) {
  try {
    if (ids && ids.length) {
      sessionStorage.setItem(ROOM_OUTFITS_KEY, JSON.stringify(ids));
    } else {
      sessionStorage.removeItem(ROOM_OUTFITS_KEY);
    }
  } catch (e) {
    console.error("synthesis.js: 待機中の服を保存できませんでした:", e);
  }
}

// 待機中の服のIDから、V2から outfit として1枚取り出す（種類が違えばブリッジが拒否する）
async function fetchRoomOutfit(id) {
  if (
    !window.MirrorSynthesisBridge ||
    typeof window.MirrorSynthesisBridge.fetchImage !== "function"
  ) {
    throw new Error(
      "window.MirrorSynthesisBridge が見つかりません。mirror-storage-v2-synthesis-bridge.js の読み込みを確認してください。"
    );
  }
  const item = await window.MirrorSynthesisBridge.fetchImage(id, "outfit");
  if (!item || !item.dataUrl) {
    throw new Error("画像を取得できませんでした: " + id);
  }
  return item;
}

// 取り込みに失敗したときは、通常の流れ（服の枚数を聞く）に戻す
function fallbackToNormalOutfitFlow(e) {
  console.error("synthesis.js: ミラールームから渡された服を取り込めませんでした:", e);
  setRoomOutfitQueue(null);
  if (!state.outfit1 && !state.outfit2) {
    outfitCountChoice.style.display = "flex";
  } else {
    // 服1だけ入っている：残りの服は、通常どおり自分で選ぶ
    outfitPhotoRow.style.display = "flex";
    outfit2FileBtn.style.display = state.outfitCount === 2 && !state.outfit2 ? "inline-flex" : "none";
  }
  alert("ミラールームから選んだ服を読み込めませんでした。服を選び直してください。");
}

// 人物OKのあと：待機していた服のうち、まず1着目（服1）だけを出す。
// 2着の場合、服2のIDは待機させたまま（服1のOKで出す）
async function applyRoomOutfits(ids) {
  try {
    const first = await fetchRoomOutfit(ids[0]);

    // 枚数は渡されたIDの数で決まる（「服は何枚ですか？」は出さない）
    chooseOutfitCount(ids.length);
    setRoomOutfitQueue(ids.slice(1)); // 残り（服2）は待機のまま
    await placeOutfitImage("outfit1", first.dataUrl, { kind: "v2", id: ids[0] });

    if (ids.length === 2) {
      // 服2は、服1のOKが押されるまで出さない。自分で選ぶボタンは出さず、OKを出す
      outfitPhotoRow.style.display = "none";
      confirmBtn.style.display = "block";
    }
  } catch (e) {
    fallbackToNormalOutfitFlow(e);
  }
}

// 服1のOK：待機していた服2をV2から取り出して出す。以降は既存の「全部揃った」処理に合流する
async function placeQueuedRoomOutfit() {
  const queued = getRoomOutfitIds();
  confirmBtn.style.display = "none"; // 取り出している間に二重に押されないようにする
  try {
    const second = await fetchRoomOutfit(queued[0]);
    setRoomOutfitQueue(null);
    await placeOutfitImage("outfit2", second.dataUrl, { kind: "v2", id: queued[0] }); // 揃ったので、既存どおり最終のOKが出る
  } catch (e) {
    fallbackToNormalOutfitFlow(e);
  }
}

/* =========================
   作業状態の保持と、30分での自動リセット
   ------------------------------------------------------------
   ・HOMEで離れても、作業状態（sessionStorageの進行状況）は消さない。
     次に開いたとき、途中から再開する。
   ・最後の操作から30分以上たっていたら、作業状態を破棄して初期状態から始める。
     判定は「最後の操作の時刻」との差で行うため、HOMEで離れていた場合も、
     スマホがスリープしていた場合も、画面を開いたままの場合も同じ。
   ・消すのは作業状態（と、V2に無い画像の一時保管分）だけ。
     V2に保存済みの人物・服・完成画像、ログイン状態には一切触れない。
   ・時刻の記録と破棄の処理は synthesis-work-state.js（共通部品）が持つ。
========================= */

function createSynthWork() {
  if (window.SynthesisWorkState) {
    return window.SynthesisWorkState.create({
      name: "normal",
      keys: [SESSION_KEY, ROOM_OUTFITS_KEY, FROM_ROOM_KEY]
    });
  }
  console.error(
    "synthesis.js: window.SynthesisWorkState が見つかりません。synthesis-work-state.js の読み込みを確認してください。"
  );
  // 共通部品が無くても合成そのものは使えるようにする（途中保存・自動リセットだけ働かない）
  return {
    touch() {},
    isExpired: () => false,
    clear() {
      try {
        sessionStorage.removeItem(SESSION_KEY);
        sessionStorage.removeItem(ROOM_OUTFITS_KEY);
        sessionStorage.removeItem(FROM_ROOM_KEY);
      } catch (e) {
        /* noop */
      }
      return Promise.resolve();
    },
    expire() {},
    startWatch() {},
    saveImage: () => Promise.resolve(false),
    loadImage: () => Promise.resolve(null)
  };
}

const synthWork = createSynthWork();

// 開いた時点で30分以上たっていたら、初期状態から始める（以降の起動処理より前に行う）
if (synthWork.isExpired()) {
  synthWork.clear();
}

synthWork.startWatch();

// 完成（Save成功）後は作業が終わっているので、以降は進行状況を書き込まない
let workFinished = false;

const PROGRESS_VERSION = 2;

// 画像そのものは保存しない。取得元（V2の画像ID／共有画像のURL／V2に無い画像の一時保管）と、
// 位置・大きさだけを保存する。
function serializeItem(item) {
  if (!item) return null;

  return {
    source: item.source || { kind: "local" },
    x: item.x,
    y: item.y,
    width: item.width,
    height: item.height
  };
}

function saveProgress() {
  if (workFinished) return;

  try {
    // 期限切れの古い状態が残っていれば、書き込む前に破棄される
    synthWork.touch();

    sessionStorage.setItem(
      SESSION_KEY,
      JSON.stringify({
        v: PROGRESS_VERSION,
        person: serializeItem(state.person),
        outfit1: serializeItem(state.outfit1),
        outfit2: serializeItem(state.outfit2),
        personLocked: state.personLocked,
        outfitCount: state.outfitCount,
        outfitsLocked: state.outfitsLocked,
        activeTarget: state.activeTarget
      })
    );
  } catch (e) {
    console.error(
      "synthesis.js: 進行状況の保存に失敗しました:",
      e
    );
  }
}

// 保存してある取得元から、画像（dataUrl）を取り出す。取り出せなければ例外
async function loadSavedImage(key, saved) {
  const src = saved && saved.source;

  if (!src) throw new Error("画像の取得元がありません: " + key);

  let dataUrl = null;

  if (src.kind === "v2") {
    if (
      !window.MirrorSynthesisBridge ||
      typeof window.MirrorSynthesisBridge.fetchImage !== "function"
    ) {
      throw new Error("window.MirrorSynthesisBridge が見つかりません");
    }

    const item = await window.MirrorSynthesisBridge.fetchImage(
      src.id,
      key === "person" ? "person" : "outfit"
    );

    dataUrl = item && item.dataUrl;
  } else if (src.kind === "shared") {
    dataUrl = src.url;
  } else if (src.kind === "local") {
    dataUrl = await synthWork.loadImage(key);
  }

  if (!dataUrl) throw new Error("画像を取り出せませんでした: " + key);

  return dataUrl;
}

/* =========================
   進行状態の復元
========================= */

// 復元できない状態は、安全に初期状態へ戻す（作業状態と一時保管分だけを消す。V2は触らない）
function discardUnrestorableProgress() {
  synthWork.clear();
}

async function restoreProgressFromSession() {
  let raw;

  try {
    raw = sessionStorage.getItem(SESSION_KEY);
  } catch (e) {
    return false;
  }

  if (!raw) return false;

  let data;

  try {
    data = JSON.parse(raw);
  } catch (e) {
    discardUnrestorableProgress();
    return false;
  }

  // 古い形式（画像そのものを保存していた版）は復元せず、初期状態から始める
  if (!data || data.v !== PROGRESS_VERSION) {
    discardUnrestorableProgress();
    return false;
  }

  // 先に画像を全部取り出す。1枚でも取り出せなければ、画面には何も反映せず初期状態に戻す
  const loaded = {};

  try {
    for (const key of ["person", "outfit1", "outfit2"]) {
      const saved = data[key];

      if (!saved) continue;

      if (
        ![saved.x, saved.y, saved.width, saved.height].every(Number.isFinite) ||
        saved.width <= 0 ||
        saved.height <= 0
      ) {
        throw new Error("位置・大きさが正しくありません: " + key);
      }

      const dataUrl = await loadSavedImage(key, saved);
      const img = await loadImageElement(dataUrl);

      loaded[key] = {
        img,
        dataUrl,
        source: saved.source,
        x: saved.x,
        y: saved.y,
        width: saved.width,
        height: saved.height
      };
    }

    if (data.personLocked && !loaded.person) {
      throw new Error("人物がありません");
    }
  } catch (e) {
    console.error(
      "synthesis.js: 途中の作業を復元できなかったため、初期状態に戻します:",
      e
    );
    discardUnrestorableProgress();
    return false;
  }

  selectArea.style.display = "none";
  synthesisArea.classList.add("active");

  state.person = loaded.person || null;
  state.outfit1 = loaded.outfit1 || null;
  state.outfit2 = loaded.outfit2 || null;

  state.personLocked = !!data.personLocked;
  state.outfitCount =
    data.outfitCount === 1 || data.outfitCount === 2
      ? data.outfitCount
      : null;

  const placedCount =
    (state.outfit1 ? 1 : 0) +
    (state.outfit2 ? 1 : 0);

  // OK（服の確定）まで進んでいた場合だけ、その段階を復元する
  state.outfitsLocked =
    !!data.outfitsLocked &&
    !!state.person &&
    !!state.outfitCount &&
    placedCount >= state.outfitCount;

  // outfitsLockedを先に決めてから描く（確定後は首元のなじませがかかる）
  ["person", "outfit1", "outfit2"].forEach(redrawTarget);

  updateMoveBtnThumbnails();

  if (state.person) {
    hideProfileControls();
    profilePhotoRow.style.display = "none";
    activateSynthesisModeText();

    confirmBtn.style.display =
      state.personLocked ? "none" : "block";
  }

  if (
    state.personLocked &&
    !state.outfitCount
  ) {
    const roomIds = getRoomOutfitIds();

    if (roomIds) {
      // ミラールームから渡された服を取り込む途中だった：続きから取り込む
      await applyRoomOutfits(roomIds);
      return true; // 以降の表示は、服を置く処理（placeOutfitImage）が整える
    } else {
      outfitCountChoice.style.display = "flex";
    }
  }

  if (state.outfitCount) {
    // 必要枚数が全部揃っている
    if (placedCount >= state.outfitCount) {
      outfitPhotoRow.style.display = "none";
      profilePhotoRow.style.display = "none";

      profileMoveBtn.style.display = "block";
      outfitMoveBtn1.style.display = "block";

      outfitMoveBtn2.style.display =
        state.outfitCount === 2
          ? "block"
          : "none";

      // 2回目のOK待ち
      if (state.personLocked && !state.outfitsLocked) {
        confirmBtn.style.display = "block";
      }
    }

    // まだ必要枚数が揃っていない
    else {
      outfitPhotoRow.style.display = "flex";

      const outfitPhotoLabel =
        outfitPhotoRow.querySelector(".photoBtnLabel");

      if (outfitPhotoLabel && placedCount > 0) {
        outfitPhotoLabel.style.display = "none";
      }

      outfitFileBtn.style.display =
        state.outfit1
          ? "none"
          : "inline-flex";

      outfit2FileBtn.style.display =
        state.outfitCount === 2 &&
        !state.outfit2
          ? "inline-flex"
          : "none";

      // ミラールーム経由で、服2が待機中：服1のOKを出し直す
      if (state.outfit1 && !state.outfit2 && getRoomOutfitIds()) {
        outfitPhotoRow.style.display = "none";
        confirmBtn.style.display = "block";
      }
    }
  }

  // 服の確定（2回目のOK）後：Saveができる段階
  if (state.outfitsLocked) {
    confirmBtn.style.display = "none";

    profileMoveBtn.style.display = "none";
    outfitMoveBtn1.style.display = "none";
    outfitMoveBtn2.style.display = "none";

    synehsisFrame.style.display = "block";
    synthesisModeText.style.display = "none";

    saveBtn.style.display = "block";
  }

  const savedTarget = data.activeTarget;

  setActiveTarget(
    ["person", "outfit1", "outfit2"].includes(savedTarget) &&
      state[savedTarget]
      ? savedTarget
      : "person"
  );

  return true;
}

/* =========================
   対象切替
========================= */

function setActiveTarget(key) {
  state.activeTarget = key;

  [
    profileMoveBtn,
    outfitMoveBtn1,
    outfitMoveBtn2
  ].forEach((btn) => {
    btn.classList.remove("active");
  });

  if (key === "person") {
    profileMoveBtn.classList.add("active");
  }

  if (key === "outfit1") {
    outfitMoveBtn1.classList.add("active");
  }

  if (key === "outfit2") {
    outfitMoveBtn2.classList.add("active");
  }

  updateDirectManipulationUi();
}

setActiveTarget("person");

/* =========================
   Moveボタンのサムネイル
========================= */

function updateMoveBtnThumbnails() {
  profileMoveBtn.style.backgroundImage =
    state.person &&
    state.person.dataUrl
      ? `url(${state.person.dataUrl})`
      : "none";

  outfitMoveBtn1.style.backgroundImage =
    state.outfit1 &&
    state.outfit1.dataUrl
      ? `url(${state.outfit1.dataUrl})`
      : "none";

  outfitMoveBtn2.style.backgroundImage =
    state.outfit2 &&
    state.outfit2.dataUrl
      ? `url(${state.outfit2.dataUrl})`
      : "none";
}

profileMoveBtn.addEventListener(
  "click",
  () => {
    setActiveTarget("person");
  }
);

outfitMoveBtn1.addEventListener(
  "click",
  () => {
    if (state.outfit1) {
      setActiveTarget("outfit1");
    }
  }
);

outfitMoveBtn2.addEventListener(
  "click",
  () => {
    if (state.outfit2) {
      setActiveTarget("outfit2");
    }
  }
);

/* =========================
   合成モード演出
========================= */

const synthesisModeText =
  document.getElementById(
    "synthesisModeText"
  );

function activateSynthesisModeText() {
  synthesisModeText.style.display = "flex";

  synthesisModeText.classList.add(
    "patapata"
  );
}

/* =========================
   人物
========================= */

// source：画像の取得元。V2なら {kind:"v2", id}、共有画像なら {kind:"shared", url}。
// 渡さない場合（カメラで撮った直後の写真など）は、V2に無い画像として一時保管する。
async function placePersonImage(dataUrl, source) {
  const img =
    await loadImageElement(dataUrl);

  state.person =
    fitToCanvasCentered(
      canvas1,
      img
    );

  state.person.dataUrl = dataUrl;
  state.person.source = source || { kind: "local" };

  const storedLocal = source
    ? null
    : synthWork.saveImage("person", dataUrl);

  redrawTarget("person");

  setActiveTarget("person");

  updateMoveBtnThumbnails();

  hideProfileControls();

  profilePhotoRow.style.display = "none";

  confirmBtn.style.display = "block";

  activateSynthesisModeText();

  if (storedLocal) await storedLocal;

  saveProgress();
}

/* =========================
   OK
========================= */

confirmBtn.addEventListener(
  "click",
  () => {

    // 1回目のOK
    if (
      !state.person ||
      !state.personLocked
    ) {
      if (
        !state.person ||
        state.personLocked
      ) {
        return;
      }

      state.personLocked = true;

      confirmBtn.style.display = "none";

      // ミラールームから服を渡されている場合だけ、枚数の質問を飛ばして
      // 渡された服（1枚／2枚）を自動で入れる
      const roomOutfitIds = getRoomOutfitIds();

      if (roomOutfitIds) {
        saveProgress();
        applyRoomOutfits(roomOutfitIds);
        return;
      }

      outfitCountChoice.style.display =
        "flex";

      saveProgress();

      return;
    }

    // ミラールームから来た2着の場合：服1のOK → 待機していた服2を出す
    if (
      state.personLocked &&
      state.outfitCount === 2 &&
      state.outfit1 &&
      !state.outfit2 &&
      getRoomOutfitIds()
    ) {
      placeQueuedRoomOutfit();
      return;
    }

    // 2回目のOK
    const placedCount =
      (state.outfit1 ? 1 : 0) +
      (state.outfit2 ? 1 : 0);

    if (
      state.outfitsLocked ||
      !state.outfitCount ||
      placedCount <
        state.outfitCount
    ) {
      return;
    }

    state.outfitsLocked = true;

    confirmBtn.style.display = "none";

    // 個別操作ボタンを消す
profileMoveBtn.style.display = "none";
outfitMoveBtn1.style.display = "none";
outfitMoveBtn2.style.display = "none";
    
synehsisFrame.style.display = "block";

    synthesisModeText.style.display =
      "none";

    // 服が確定したこのタイミングで、首元・襟元の自動なじませをかける
    redrawTarget("outfit1");
    redrawTarget("outfit2");

    saveBtn.style.display = "block";

    saveProgress();
  }
);

/* =========================
   服枚数選択
========================= */

function chooseOutfitCount(count) {
  state.outfitCount = count;

  outfitCountChoice.style.display =
    "none";

  outfitPhotoRow.style.display =
    "flex";

  outfitFileBtn.style.display =
    "inline-flex";

  outfit2FileBtn.style.display =
    count === 2
      ? "inline-flex"
      : "none";

  saveProgress();
}

countOneBtn.addEventListener(
  "click",
  () => chooseOutfitCount(1)
);

countTwoBtn.addEventListener(
  "click",
  () => chooseOutfitCount(2)
);

/* =========================
   人物：カメラ
========================= */

profileCameraBtn.addEventListener(
  "click",
  () => {
    profileCameraInput.click();
  }
);

profileCameraInput.addEventListener(
  "change",
  async (e) => {
    const file = e.target.files[0];

    profileCameraInput.value = "";

    if (!file) return;

    const dataUrl =
      await readFileAsDataUrl(file);

    await placePersonImage(dataUrl);
  }
);

/* =========================
   人物：ルナ
========================= */

profileFileBtn.addEventListener(
  "click",
  () => {
    const returnUrl =
      window.location.origin +
      window.location.pathname;

    const url =
      "/storage-place?target=profile&return=" +
      encodeURIComponent(returnUrl);

    window.location.href = url;
  }
);

/* =========================
   服1・服2
========================= */

async function placeOutfitImage(
  key,
  dataUrl,
  source
) {
  const canvas = canvasFor(key);

  const img =
    await loadImageElement(dataUrl);

  state[key] =
    fitToCanvasCentered(
      canvas,
      img
    );

  state[key].dataUrl = dataUrl;
  state[key].source = source || { kind: "local" };

  const storedLocal = source
    ? null
    : synthWork.saveImage(key, dataUrl);

  redrawTarget(key);

  setActiveTarget(key);

  updateMoveBtnThumbnails();

  const placedCount =
    (state.outfit1 ? 1 : 0) +
    (state.outfit2 ? 1 : 0);

  // まだ必要枚数が揃っていない
  // 2枚選択で服1を入れた後は
  // 服2ボタンだけを残す
  if (
    state.outfitCount &&
    placedCount <
      state.outfitCount
  ) {
    outfitPhotoRow.style.display =
      "flex";

    profilePhotoRow.style.display =
      "none";

    const outfitPhotoLabel =
      outfitPhotoRow.querySelector(
        ".photoBtnLabel"
      );

    if (outfitPhotoLabel) {
      outfitPhotoLabel.style.display =
        "none";
    }

    outfitFileBtn.style.display =
      state.outfit1
        ? "none"
        : "inline-flex";

    outfit2FileBtn.style.display =
      state.outfitCount === 2 &&
      !state.outfit2
        ? "inline-flex"
        : "none";
  }

  // 必要枚数が全部揃った
  if (
    state.outfitCount &&
    placedCount >=
      state.outfitCount
  ) {
    activateSynthesisModeText();

    if (!state.outfitsLocked) {
      confirmBtn.style.display =
        "block";
    }

    outfitPhotoRow.style.display =
      "none";

    profilePhotoRow.style.display =
      "none";

    profileMoveBtn.style.display =
      "block";

    outfitMoveBtn1.style.display =
      "block";

    outfitMoveBtn2.style.display =
      state.outfitCount === 2
        ? "block"
        : "none";
  }

  if (storedLocal) await storedLocal;

  saveProgress();
}

/* =========================
   服1・服2：ルナ
========================= */

outfitFileBtn.addEventListener(
  "click",
  () => {
    const returnUrl =
      window.location.origin +
      window.location.pathname;

    const url =
      "/storage-place?target=outfit1&return=" +
      encodeURIComponent(returnUrl);

    window.location.href = url;
  }
);

outfit2FileBtn.addEventListener(
  "click",
  () => {
    const returnUrl =
      window.location.origin +
      window.location.pathname;

    const url =
      "/storage-place?target=outfit2&return=" +
      encodeURIComponent(returnUrl);

    window.location.href = url;
  }
);

/* =========================
   ルナから戻った画像を反映
========================= */

async function restoreFromStorageReturn() {
  const params =
    new URLSearchParams(
      window.location.search
    );

  const imageId =
    params.get("imageId");

  const target =
    params.get("target");

  const sharedUrl =
    params.get("sharedUrl");

  if (!imageId || !target) return;

  if (
    target !== "profile" &&
    target !== "outfit1" &&
    target !== "outfit2"
  ) {
    return;
  }

  const cleanUrl =
    window.location.origin +
    window.location.pathname;

  window.history.replaceState(
    {},
    "",
    cleanUrl
  );

  try {
    let dataUrl;

    if (sharedUrl) {
      // 共有画像(Cloudinary)：ローカルDBには無いので、渡されたURLをそのまま使う
      dataUrl = sharedUrl;
    } else {
      // ルナが返した imageId（MirrorStorageV2 の画像ID）で、
      // 新ストレージから人物・服を1枚取得する
      if (
        !window.MirrorSynthesisBridge ||
        typeof window.MirrorSynthesisBridge.fetchImage !==
          "function"
      ) {
        console.error(
          "synthesis.js: window.MirrorSynthesisBridge が見つかりません。mirror-storage-v2-synthesis-bridge.js の読み込みを確認してください。"
        );

        return;
      }

      const expectedType =
        target === "profile"
          ? "person"
          : "outfit";

      const item =
        await window.MirrorSynthesisBridge.fetchImage(
          imageId,
          expectedType
        );

      if (!item || !item.dataUrl) return;

      dataUrl = item.dataUrl;
    }

    selectArea.style.display = "none";

    synthesisArea.classList.add(
      "active"
    );

    // 取得元（V2の画像ID／共有画像のURL）を一緒に渡す。保存するのはこの取得元だけ
    const source = sharedUrl
      ? { kind: "shared", url: sharedUrl }
      : { kind: "v2", id: imageId };

    if (target === "profile") {
      await placePersonImage(
        dataUrl,
        source
      );
    } else {
      await placeOutfitImage(
        target,
        dataUrl,
        source
      );
    }
  } catch (e) {
    console.error(
      "synthesis.js: ストレージからの画像取得に失敗しました:",
      e
    );
  }
}

/* =========================
   起動時
   更新・ブラウザ戻るなら最初から
   通常のルナ往復なら復元
========================= */

const pageNavigation =
  performance.getEntriesByType(
    "navigation"
  )[0];

const resetOnOpen =
  pageNavigation &&
  (
    pageNavigation.type === "reload" ||
    pageNavigation.type ===
      "back_forward"
  );

const enteredFromRoom = captureRoomOutfitsFromUrl();

if (resetOnOpen && !enteredFromRoom) {
  // 更新・ブラウザの戻るは、これまでどおり最初から
  synthWork.clear();

  window.history.replaceState(
    {},
    "",
    window.location.pathname
  );
} else if (enteredFromRoom) {
  // ミラールームから入った：モード選択を出さず、ノーマル合成の最初の画面（人物の選択）から始める
  // （服のIDは預かり済み。人物の確定後に、服1 → 服2 の順に出す）
  openNormalSynthesisDirectly();
} else {
  restoreProgressFromSession()
    .then(() =>
      restoreFromStorageReturn()
    );
}

// 待機中の服がある間（ルナ等から戻ってきた場合も）は、モード選択を出さない
if (getRoomOutfitIds()) {
  openNormalSynthesisDirectly();
}

/* =========================
   D-pad・拡大縮小
========================= */
function moveActive(
  dx,
  dy,
  persist = true
) {
  if (state.outfitsLocked) {
    ["person", "outfit1", "outfit2"].forEach((key) => {
      const item = state[key];
      if (!item) return;

      item.x += dx;
      item.y += dy;

      redrawTarget(key);
    });

    if (persist) saveProgress();
    return;
  }

  const key = state.activeTarget;
  const item = state[key];

  if (!item) return;

  item.x += dx;
  item.y += dy;

  redrawTarget(key);
  if (persist) saveProgress();
}

function zoomActive(
  factor,
  persist = true
) {
  if (state.outfitsLocked) {
    ["person", "outfit1", "outfit2"].forEach((key) => {
      const item = state[key];
      if (!item) return;

      const centerX = item.x + item.width / 2;
      const centerY = item.y + item.height / 2;

      item.width *= factor;
      item.height *= factor;

      item.x = centerX - item.width / 2;
      item.y = centerY - item.height / 2;

      redrawTarget(key);
    });

    if (persist) saveProgress();
    return;
  }

  const key = state.activeTarget;
  const item = state[key];

  if (!item) return;

  const centerX = item.x + item.width / 2;
  const centerY = item.y + item.height / 2;

  item.width *= factor;
  item.height *= factor;

  item.x = centerX - item.width / 2;
  item.y = centerY - item.height / 2;

  redrawTarget(key);
  if (persist) saveProgress();
}

moveUpBtn.addEventListener(
  "click",
  () =>
    moveActive(
      0,
      -state.moveStep
    )
);

moveDownBtn.addEventListener(
  "click",
  () =>
    moveActive(
      0,
      state.moveStep
    )
);

moveLeftBtn.addEventListener(
  "click",
  () =>
    moveActive(
      -state.moveStep,
      0
    )
);

moveRightBtn.addEventListener(
  "click",
  () =>
    moveActive(
      state.moveStep,
      0
    )
);

zoomInBtn.addEventListener(
  "click",
  () =>
    zoomActive(
      1 + ZOOM_STEP
    )
);

zoomOutBtn.addEventListener(
  "click",
  () =>
    zoomActive(
      1 - ZOOM_STEP
    )
);

/* =========================
   直接操作
   ・マウス / 1本指ドラッグ：移動
   ・2本指ピンチ：拡大縮小
========================= */

const directPointers = new Map();
let directGesture = null;

function isDirectGestureSurface(target) {
  return (
    target === canvasInteractionArea ||
    target === canvas1 ||
    target === canvas2 ||
    target === canvas3
  );
}

function pointerCenter(points) {
  const total = points.reduce(
    (sum, point) => ({
      x: sum.x + point.x,
      y: sum.y + point.y
    }),
    { x: 0, y: 0 }
  );

  return {
    x: total.x / points.length,
    y: total.y / points.length
  };
}

function pointerDistance(a, b) {
  return Math.hypot(
    b.x - a.x,
    b.y - a.y
  );
}

function displayDeltaToCanvas(dx, dy) {
  const rect =
    canvasInteractionArea
      .getBoundingClientRect();

  return {
    x: dx * canvas1.width / rect.width,
    y: dy * canvas1.height / rect.height
  };
}

function beginDirectGesture() {
  const points =
    Array.from(directPointers.values());

  if (points.length === 1) {
    directGesture = {
      type: "drag",
      center: pointerCenter(points)
    };
    return;
  }

  if (points.length >= 2) {
    directGesture = {
      type: "pinch",
      center: pointerCenter(points),
      distance: pointerDistance(
        points[0],
        points[1]
      )
    };
  }
}

function finishDirectPointer(e) {
  if (!directPointers.has(e.pointerId)) {
    return;
  }

  directPointers.delete(e.pointerId);

  if (directPointers.size > 0) {
    beginDirectGesture();
  } else {
    directGesture = null;
    canvasInteractionArea.classList.remove(
      "dragging"
    );

    saveProgress();
  }
}

canvasInteractionArea.addEventListener(
  "pointerdown",
  (e) => {
    if (
      !canManipulateDirectly() ||
      !isDirectGestureSurface(e.target) ||
      (e.pointerType === "mouse" &&
        e.button !== 0)
    ) {
      return;
    }

    e.preventDefault();

    canvasInteractionArea.setPointerCapture(
      e.pointerId
    );

    directPointers.set(e.pointerId, {
      x: e.clientX,
      y: e.clientY
    });

    beginDirectGesture();

    canvasInteractionArea.classList.add(
      "dragging"
    );
  }
);

canvasInteractionArea.addEventListener(
  "pointermove",
  (e) => {
    if (
      !canManipulateDirectly() ||
      !directPointers.has(e.pointerId)
    ) {
      return;
    }

    e.preventDefault();

    directPointers.set(e.pointerId, {
      x: e.clientX,
      y: e.clientY
    });

    const points =
      Array.from(directPointers.values());

    if (
      points.length === 1 &&
      directGesture &&
      directGesture.type === "drag"
    ) {
      const center = pointerCenter(points);
      const delta = displayDeltaToCanvas(
        center.x - directGesture.center.x,
        center.y - directGesture.center.y
      );

      moveActive(
        delta.x,
        delta.y,
        false
      );

      directGesture.center = center;
      return;
    }

    if (
      points.length >= 2 &&
      directGesture &&
      directGesture.type === "pinch"
    ) {
      const center = pointerCenter(points);
      const distance = pointerDistance(
        points[0],
        points[1]
      );

      const delta = displayDeltaToCanvas(
        center.x - directGesture.center.x,
        center.y - directGesture.center.y
      );

      moveActive(
        delta.x,
        delta.y,
        false
      );

      if (
        directGesture.distance > 0 &&
        distance > 0
      ) {
        const factor = Math.min(
          1.25,
          Math.max(
            0.75,
            distance /
              directGesture.distance
          )
        );

        zoomActive(factor, false);
      }

      directGesture.center = center;
      directGesture.distance = distance;
      return;
    }

    beginDirectGesture();
  }
);

canvasInteractionArea.addEventListener(
  "pointerup",
  finishDirectPointer
);

canvasInteractionArea.addEventListener(
  "pointercancel",
  finishDirectPointer
);

canvasInteractionArea.addEventListener(
  "lostpointercapture",
  finishDirectPointer
);

/* =========================
   移動幅切り替え
========================= */

const moveSmallBtn =
  document.getElementById(
    "moveSmallBtn"
  );

const moveMediumBtn =
  document.getElementById(
    "moveMediumBtn"
  );

const moveBigBtn =
  document.getElementById(
    "moveBigBtn"
  );

const moveStepBtns = [
  moveSmallBtn,
  moveMediumBtn,
  moveBigBtn
];

function setMoveStep(
  step,
  activeBtn
) {
  state.moveStep = step;

  moveStepBtns.forEach((btn) => {
    btn.classList.toggle(
      "active",
      btn === activeBtn
    );
  });
}

moveSmallBtn.addEventListener(
  "click",
  () =>
    setMoveStep(
      Number(
        moveSmallBtn.dataset.step
      ),
      moveSmallBtn
    )
);

moveMediumBtn.addEventListener(
  "click",
  () =>
    setMoveStep(
      Number(
        moveMediumBtn.dataset.step
      ),
      moveMediumBtn
    )
);

moveBigBtn.addEventListener(
  "click",
  () =>
    setMoveStep(
      Number(
        moveBigBtn.dataset.step
      ),
      moveBigBtn
    )
);

setMoveStep(
  Number(
    moveSmallBtn.dataset.step
  ),
  moveSmallBtn
);

/* =========================
   ブラウザ戻る時の
   キャッシュ復元対策
========================= */

window.addEventListener(
  "pageshow",
  (event) => {
    if (event.persisted) {
      synthWork.clear();

      window.history.replaceState(
        {},
        "",
        window.location.pathname
      );

      window.location.href =
        window.location.pathname;
    }
  }
);

/* =========================
   Save / 完成プレビュー（追加分のみ）
   現在の3枚のcanvasをそのまま重ねるため、
   首元・襟元の自動なじませをかけた状態も完成画像へ反映される。
========================= */
function buildCompositeDataUrl() {
  ensureCanvasSized(canvas1);
  ensureCanvasSized(canvas2);
  ensureCanvasSized(canvas3);

  const off = document.createElement("canvas");
  off.width = canvas1.width;
  off.height = canvas1.height;
  const octx = off.getContext("2d");

  octx.drawImage(canvas1, 0, 0);
  octx.drawImage(canvas2, 0, 0);
  octx.drawImage(canvas3, 0, 0);

  return off.toDataURL("image/png");
}

saveBtn.addEventListener("click", async () => {
  if (!state.outfitsLocked) return;

  let dataUrl;
  try {
    dataUrl = buildCompositeDataUrl();
  } catch (e) {
    console.error("synthesis.js: 合成画像の書き出しに失敗しました:", e);
    alert("保存に失敗しました。もう一度お試しください。");
    return;
  }

  // 新ストレージ：このSaveで生成した完成画像を、そのまま
  // 新ストレージ(MirrorStorageV2)へcompositeとして1回だけ保存する。
  // 「最新画像を探す」のではなく、このSave操作で作った dataUrl をそのまま渡す。
  // 得られたIDは、今後ミラールームへ渡すため state.lastSavedCompositeId に保持する。
  // 修正(STEP3補正)：ここで有効なIDが得られた場合だけをSave成功として扱う。
  // 新ストレージが存在しない／保存に失敗した／IDが取得できなかった場合は
  // 保存成功として扱わず、この後の画面遷移（Canvasを隠す等）を行わない。
  state.lastSavedCompositeId = null;
  let saveError = null; // 保存枚数の上限などで保存できなかったときの理由
  try {
    if (window.MirrorStorageV2 && typeof window.MirrorStorageV2.registerComposite === "function") {
      const savedV2 = await window.MirrorStorageV2.registerComposite(dataUrl);
      if (savedV2 && savedV2.id) {
        state.lastSavedCompositeId = savedV2.id;
      } else {
        console.error("synthesis.js: 新ストレージ(MirrorStorageV2)への保存結果から画像IDを取得できませんでした。");
      }
    } else {
      console.error("synthesis.js: window.MirrorStorageV2 が見つからず、新ストレージへの保存ができませんでした。");
    }
  } catch (e) {
    console.error("synthesis.js: 新ストレージ(MirrorStorageV2)への保存に失敗しました:", e);
    saveError = e;
  }

  if (!state.lastSavedCompositeId) {
    // 保存枚数の上限に達しているときは、その理由をそのまま伝える（合成の画面はそのまま残る）
    alert(saveError && saveError.code === "LIMIT_REACHED"
      ? saveError.message
      : "保存に失敗しました。もう一度お試しください。");
    return;
  }

canvas1.style.display = "none";
canvas2.style.display = "none";
canvas3.style.display = "none";

profileMoveBtn.style.display = "none";
outfitMoveBtn1.style.display = "none";
outfitMoveBtn2.style.display = "none";


saveBtn.style.display = "none";

synehsisFrame.style.display = "none";

finalPreviewImg.src = dataUrl;
finalPreviewWrap.style.display = "block";

// ミラールームから来た合成だけ、完成後にDressUpボタンを出す（通常の合成では出さない）
showDressUpButtonIfFromRoom();

// 完成して、V2へ保存できた：作業は終わったので、作業状態を片づける
// （次に開いたときに、終わった作業の途中が復元されないようにする。V2の画像は消さない）
workFinished = true;
synthWork.clear();
});

/* =========================
   DressUp（ミラールーム経由の合成だけ）
   Saveで作ったV2のcomposite画像のIDを、ミラールームの鏡へ渡す
========================= */

const dressUpBtn = document.getElementById("dressUpBtn");

function showDressUpButtonIfFromRoom() {
  if (!dressUpBtn || !isFromMirrorRoom() || !state.lastSavedCompositeId) return;
  dressUpBtn.style.display = "block";
  dressUpBtn.style.pointerEvents = "auto";
  dressUpBtn.style.zIndex = "700"; // 完成プレビュー(z-index:600)より前に出す
}

if (dressUpBtn) {
  dressUpBtn.addEventListener("click", () => {
    const id = state.lastSavedCompositeId;
    if (!id) return;
    try {
      sessionStorage.setItem(DRESSUP_KEY, id);
    } catch (e) {
      console.error("synthesis.js: DressUp用のIDを保持できませんでした:", e);
      return;
    }
    clearFromMirrorRoom();
    // スマホ幅ならスマホ版のミラールームへ戻る
    window.location.href = window.innerWidth <= 768 ? "/mobile-mirror" : "/mirror";
  });
}
