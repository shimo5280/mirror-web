(function () {
  "use strict";

  // // 新規追加：スマートフォンのホーム画面へ戻る
  document.getElementById("homeBtn").addEventListener("click", () => {
    // HOMEでは作業状態を消さない（今の状態を保存し、最後の操作の時刻を更新して戻る）
    saveProgress();
    synthWork.touch();
    window.location.href = "/smartphone";
  });

  // Setup
  // ---------------------------------------------------------------

  const canvas = document.getElementById("stage");
  const ctx = canvas.getContext("2d");
  // 新規追加：服専用canvas。人物canvas(#stage)の上に重ねる。
  // 首元・襟元の自動なじませを服だけにかけられるよう、描画先を分けている。
  const clothCanvas = document.getElementById("stageCloth");
  const clothCtx = clothCanvas.getContext("2d");

  const CANVAS_W = canvas.width;
  const CANVAS_H = canvas.height;

  const MIN_OVERLAP_PX = 40;
  const MIN_PCT = 10;
  const MAX_PCT = 300;

  const layers = { person: null, cloth: null };
  const initial = { person: null, cloth: null };

  let activeLayer = "person";
  // OKを押したか（ノーマル合成と同じ、OK後に首元・襟元の自動なじませ・SAVEが使える）
  let outfitsLocked = false;

  // シンプル合成の段階：
  //   "person" … 人物だけを動かして合わせる（服は選べない・動かない）
  //   "cloth"  … 人物は固定。服だけを動かして合わせる
  //   "done"   … 服OK後。人物＋服をまとめて自動で真ん中に寄せ、画面に収まる大きさにして完全に固定（SAVEできる）
  let stage = "person";
  // 「服OK」を押す直前の位置・大きさ（完成から「戻る」で、自動で寄せる前に戻すため）
  let preDoneViews = null;

  // ---------------------------------------------------------------
  // Layer model
  // ---------------------------------------------------------------

  function createLayerState(img) {
    const maxW = CANVAS_W * 0.78;
    const maxH = CANVAS_H * 0.78;
    const fitScale = Math.min(maxW / img.width, maxH / img.height, 1);

    return {
      img,
      natW: img.width,
      natH: img.height,
      baseScale: fitScale,
      x: CANVAS_W / 2,
      y: CANVAS_H / 2,
      pctW: 100,
      pctH: 100
    };
  }

  function cloneState(state) {
    return {
      img: state.img,
      natW: state.natW,
      natH: state.natH,
      baseScale: state.baseScale,
      x: state.x,
      y: state.y,
      pctW: state.pctW,
      pctH: state.pctH
    };
  }

  function currentSize(state) {
    return {
      w: state.natW * state.baseScale * (state.pctW / 100),
      h: state.natH * state.baseScale * (state.pctH / 100)
    };
  }

  // ---------------------------------------------------------------
  // Drawing
  // ---------------------------------------------------------------

  // 人物はctx(#stage)へ、服はclothCtx(#stageCloth)へ、別々に描画する
  function draw() {
    ctx.clearRect(0, 0, CANVAS_W, CANVAS_H);
    drawLayer(ctx, layers.person, "#7fb3d9", "person");

    clothCtx.clearRect(0, 0, CANVAS_W, CANVAS_H);
    drawLayer(clothCtx, layers.cloth, "#e0a35c", "cloth");

    // 服の確定後（OK以降）は、首元・襟元付近だけを自動でなじませる。
    // draw()は移動・拡大縮小のたびに毎回呼ばれるため、ここでかけ直すことで
    // 常に最新の位置・大きさに合わせて反映される。
    if (outfitsLocked && layers.cloth) {
      applyAutoNeckBlend(layers.cloth);
    }

    // 位置・大きさ・選択中のレイヤーの変化を、少し間を置いて保存する
    scheduleSave();
  }

  /* ---------------------------------------------------------------
     首元・襟元の自動なじませ
     ---------------------------------------------------------------
     服画像の最上部（襟・首元が人物と重なりやすい部分）だけを、
     ごく薄いグラデーションで自動的にフェードさせる。
     ユーザーが操作する消しゴムではなく、固定範囲・固定強さの
     自動処理のため、広い範囲を誤って消してしまうことはない。
  --------------------------------------------------------------- */

  const NECK_BLEND_HEIGHT_RATIO = 0.06; // 服の高さに対して、上から何%をなじませるか
  const NECK_BLEND_STRENGTH = 0.55; // なじませの最大強さ（0〜1）

  function applyAutoNeckBlend(state) {
    const { w, h } = currentSize(state);
    const top = state.y - h / 2;
    const left = state.x - w / 2;
    const blendHeight = Math.max(6, h * NECK_BLEND_HEIGHT_RATIO);

    clothCtx.save();

    clothCtx.beginPath();
    clothCtx.rect(left, top, w, blendHeight);
    clothCtx.clip();

    clothCtx.globalCompositeOperation = "destination-out";

    const grad = clothCtx.createLinearGradient(0, top, 0, top + blendHeight);
    grad.addColorStop(0, `rgba(0,0,0,${NECK_BLEND_STRENGTH})`);
    grad.addColorStop(1, "rgba(0,0,0,0)");

    clothCtx.fillStyle = grad;
    clothCtx.fillRect(left, top, w, blendHeight);

    clothCtx.restore();
  }

  function drawLayer(targetCtx, state, color, layerName) {
    if (!state) return;

    const { w, h } = currentSize(state);

    targetCtx.save();
    targetCtx.translate(state.x, state.y);
    targetCtx.drawImage(state.img, -w / 2, -h / 2, w, h);
    targetCtx.restore();

    const isActive = activeLayer === layerName;

    if (isActive) {
      targetCtx.save();
      targetCtx.strokeStyle = color;
      targetCtx.lineWidth = 1.5;
      targetCtx.setLineDash([6, 5]);
      targetCtx.strokeRect(state.x - w / 2, state.y - h / 2, w, h);
      targetCtx.restore();
    }
  }

  // ---------------------------------------------------------------
  // Clamping
  // ---------------------------------------------------------------

  function clampPosition(state) {
    const { w, h } = currentSize(state);
    const hw = w / 2;
    const hh = h / 2;

    const minX = MIN_OVERLAP_PX - hw;
    const maxX = CANVAS_W - MIN_OVERLAP_PX + hw;
    const minY = MIN_OVERLAP_PX - hh;
    const maxY = CANVAS_H - MIN_OVERLAP_PX + hh;

    state.x = Math.min(Math.max(state.x, minX), maxX);
    state.y = Math.min(Math.max(state.y, minY), maxY);
  }

  function clampScale(state) {
    state.pctW = Math.min(Math.max(state.pctW, MIN_PCT), MAX_PCT);
    state.pctH = Math.min(Math.max(state.pctH, MIN_PCT), MAX_PCT);
  }

  function normalize(state) {
    clampScale(state);
    clampPosition(state);
  }

  // ---------------------------------------------------------------
  // Loading images（ルナのストレージ・カメラ連携）
  // ---------------------------------------------------------------
  //
  // person/clothの取得元（ローカルはMirrorStorageV2の画像ID、共有画像は
  // Cloudinary経由のURLを別途保持）は sessionStorage に保存する。
  //
  // ・ルナの保管庫/カメラから ?imageId=...&target=... 付きで
  //   戻ってきた場合だけ、直前の進行状況を復元し、新しい選択を反映する。
  // ・それ以外（普通の訪問・更新・ブラウザの戻るボタンなど）は、
  //   PCでもスマホでも常に最初の取得画面から始める。
  //   （ノーマル合成と同じ考え方。Navigation Timing APIは
  //    ブラウザによって挙動がばらつくため使わず、URLパラメータの
  //    有無という確実な基準で判定している）

  const SESSION_KEY = "simpleSynthesisProgress";

  /* ---------------------------------------------------------------
     作業状態の保持と、30分での自動リセット
     ---------------------------------------------------------------
     ・HOMEで離れても、作業状態（sessionStorageの進行状況）は消さない。
       次に開いたとき、人物・服の選択、位置、拡大縮小、OKまでの段階を復元する。
     ・最後の操作から30分以上たっていたら、作業状態を破棄して初期状態から始める。
       判定は「最後の操作の時刻」との差で行うため、HOMEで離れていた場合も、
       スマホがスリープしていた場合も、画面を開いたままの場合も同じ。
     ・保存するのは画像そのものではなく、取得元（V2の画像ID／共有画像のURL）と
       位置・大きさだけ。画像は復元時にV2から取り出す。
     ・消すのは作業状態だけ。V2に保存済みの人物・服・完成画像、ログイン状態には
       一切触れない。
     ・時刻の記録と破棄の処理は synthesis-work-state.js（共通部品）が持つ。
  --------------------------------------------------------------- */

  function createSynthWork() {
    if (window.SynthesisWorkState) {
      return window.SynthesisWorkState.create({
        name: "simple",
        keys: [SESSION_KEY],
        // 30分たって破棄したあとに、画面を離れる処理（pagehide）が古い状態を書き戻さないようにしてから再読み込みする
        onExpire: () => {
          workFinished = true;
          clearTimeout(saveTimer);
          window.location.reload();
        }
      });
    }
    console.error("simple-synthesis: window.SynthesisWorkState が見つかりません。synthesis-work-state.js の読み込みを確認してください。");
    // 共通部品が無くても合成そのものは使えるようにする（途中保存・自動リセットだけ働かない）
    return {
      touch() {},
      isExpired: () => false,
      clear() {
        try { sessionStorage.removeItem(SESSION_KEY); } catch (e) { /* noop */ }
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

  const PROGRESS_VERSION = 2;

  const sourceState = {
    externalReturn: null,
    // view：位置・拡大縮小（x, y, pctW, pctH）。画像を置き直したときは null
    person: { sourceId: null, sharedUrl: null, view: null },
    cloth: { sourceId: null, sharedUrl: null, view: null }
  };

  // 復元する操作段階（OK済みか、選んでいたレイヤー）
  const restoreStage = { locked: false, activeLayer: "person", stage: "person", preDoneViews: null };

  let progressReady = false; // 起動時の復元が終わるまでは、保存しない
  let workFinished = false;  // 完成（Save成功）後は、進行状況を書き込まない
  let saveTimer = null;

  function currentView(name) {
    const l = layers[name];
    return l ? { x: l.x, y: l.y, pctW: l.pctW, pctH: l.pctH } : sourceState[name].view;
  }

  function saveProgress() {
    if (!progressReady || workFinished) return;
    clearTimeout(saveTimer);
    saveTimer = null;
    try {
      const hasSource = (s) => !!(s.sourceId || s.sharedUrl);
      if (!hasSource(sourceState.person) && !hasSource(sourceState.cloth)) {
        sessionStorage.removeItem(SESSION_KEY);
        return;
      }
      // 期限切れの古い状態が残っていれば、書き込む前に破棄される
      synthWork.touch();
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({
        v: PROGRESS_VERSION,
        externalReturn: sourceState.externalReturn,
        person: { sourceId: sourceState.person.sourceId, sharedUrl: sourceState.person.sharedUrl, view: currentView("person") },
        cloth: { sourceId: sourceState.cloth.sourceId, sharedUrl: sourceState.cloth.sharedUrl, view: currentView("cloth") },
        outfitsLocked: outfitsLocked,
        activeLayer: activeLayer,
        stage: stage,
        preDoneViews: preDoneViews
      }));
    } catch (e) {
      console.error("simple-synthesis: 進行状況の保存に失敗しました:", e);
    }
  }

  // ドラッグ・スライダーなど、頻繁に呼ばれる再描画のたびに書き込まないよう、少し間を置いてまとめて保存する
  function scheduleSave() {
    if (!progressReady || workFinished || saveTimer) return;
    saveTimer = setTimeout(saveProgress, 300);
  }

  window.addEventListener("pagehide", saveProgress);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") saveProgress();
  });

  function loadProgressFromSession() {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      if (!raw) return;
      const data = JSON.parse(raw);
      if (!data || typeof data !== "object") return;
      if (data.externalReturn) sourceState.externalReturn = data.externalReturn;
      if (data.person) sourceState.person = Object.assign({ sourceId: null, sharedUrl: null, view: null }, data.person);
      if (data.cloth) sourceState.cloth = Object.assign({ sourceId: null, sharedUrl: null, view: null }, data.cloth);
      restoreStage.locked = !!data.outfitsLocked;
      if (data.activeLayer === "person" || data.activeLayer === "cloth") restoreStage.activeLayer = data.activeLayer;
      // 段階（前の版で保存された状態には無いので、そのときは OK済みか・選んでいたレイヤーから決める）
      if (data.stage === "person" || data.stage === "cloth" || data.stage === "done") {
        restoreStage.stage = data.stage;
      } else {
        restoreStage.stage = restoreStage.locked ? "done" : restoreStage.activeLayer;
      }
      if (data.preDoneViews && typeof data.preDoneViews === "object") restoreStage.preDoneViews = data.preDoneViews;
    } catch (e) {
      console.error("simple-synthesis: 進行状況の復元に失敗しました:", e);
    }
  }

  // ストレージ/カメラへ行くときの戻り先URLは、パラメータを持たせず
  // シンプルな自分自身のURLにする（進行状況はsessionStorageで持つため）
  function buildCanonicalUrl() {
    return window.location.origin + window.location.pathname;
  }

  function goToStoragePicker(pickTarget) {
    const returnUrl = buildCanonicalUrl();
    window.location.href = "/storage-place?target=" + pickTarget + "&return=" + encodeURIComponent(returnUrl);
  }

  function goToCamera(pickTarget) {
    const returnUrl = buildCanonicalUrl();
    window.location.href = "/camera?target=" + pickTarget + "&return=" + encodeURIComponent(returnUrl);
  }

  // 人物=profile / 服=outfit1 という、ルナのストレージ側が使う
  // ターゲット名に合わせている（他画面と共通のため）
  document.getElementById("personLunaBtn").addEventListener("click", () => goToStoragePicker("profile"));
  document.getElementById("personCameraBtn").addEventListener("click", () => goToCamera("profile"));
  document.getElementById("clothLunaBtn").addEventListener("click", () => goToStoragePicker("outfit1"));

  function loadImageElement(src) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      // 外部URL(Cloudinaryの共有画像など)を読み込む場合、crossOriginを
      // 指定しないとcanvasが「汚染」され、後でtoDataURL()が失敗する
      // （SAVE時に何も起きなくなる）ため必須。
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = reject;
      img.src = src;
    });
  }

  function applyLoadedImage(layerName, img) {
    const state = createLayerState(img);
    layers[layerName] = state;
    initial[layerName] = cloneState(state);
    syncSlidersToActive();
    updateAcquireChecks();
    updateConfirmEnabled();
    updateStepUi();
    draw();
    saveProgress();
  }

  function updateAcquireChecks() {
    document.getElementById("personAcquireCheck").classList.toggle("visible", !!layers.person);
    document.getElementById("clothAcquireCheck").classList.toggle("visible", !!layers.cloth);
  }

  // 旧OKボタン（今は使わない。隠したまま、押せないようにしておく）
  function updateConfirmEnabled() {
    document.getElementById("confirmBtn").disabled = true;
  }

  // 画像を取り出して置く。置けたら true、取り出せなかったら false
  async function loadFromSource(layerName, source) {
    let dataUrl = null;
    if (source.sharedUrl) {
      // 共有画像(Cloudinary)：ローカルDBには実データが無いので、
      // 渡されたURLをそのまま使う
      dataUrl = source.sharedUrl;
    } else if (source.sourceId) {
      // ルナが返した imageId（MirrorStorageV2 の画像ID）で、新ストレージから1枚取得する
      if (!window.MirrorSynthesisBridge || typeof window.MirrorSynthesisBridge.fetchImage !== "function") {
        console.error("simple-synthesis: window.MirrorSynthesisBridge が見つかりません。mirror-storage-v2-synthesis-bridge.js の読み込みを確認してください。");
        return false;
      }
      const expectedType = layerName === "person" ? "person" : "outfit";
      try {
        const item = await window.MirrorSynthesisBridge.fetchImage(source.sourceId, expectedType);
        if (item) dataUrl = item.dataUrl;
      } catch (e) {
        console.error("simple-synthesis: 新ストレージからの画像取得に失敗しました:", e);
      }
    }
    if (!dataUrl) return false;
    let img;
    try {
      img = await loadImageElement(dataUrl);
    } catch (e) {
      console.error("simple-synthesis: 画像の読み込みに失敗しました:", e);
      return false;
    }
    applyLoadedImage(layerName, img);
    return true;
  }

  function parseInitialParams() {
    const params = new URLSearchParams(window.location.search);
    const externalReturn = params.get("externalReturn");
    const imageId = params.get("imageId");
    const target = params.get("target");
    const sharedUrl = params.get("sharedUrl");

    const isReturningFromStorage = !!imageId && !!target;

    // 更新・ブラウザの戻るは、ノーマル合成と同じく最初から始める
    const nav = performance.getEntriesByType("navigation")[0];
    const resetOnOpen = !!nav && (nav.type === "reload" || nav.type === "back_forward");

    if (isReturningFromStorage) {
      // ストレージ/カメラから戻ってきた場合：直前の進行状況を復元し、新しい選択を反映する
      loadProgressFromSession();
      // 画像を選び直したので、OK前の段階に戻す（人物を選び直した→人物の段階、服を選んだ→服の段階）
      restoreStage.locked = false;
      restoreStage.preDoneViews = null;
      if (target === "profile") restoreStage.stage = "person";
      else if (target === "outfit1") restoreStage.stage = "cloth";
    } else if (!externalReturn && !resetOnOpen) {
      // ふつうの訪問（HOMEから開き直したなど）：途中の作業が残っていれば、そこから再開する
      loadProgressFromSession();
      history.replaceState({}, "", buildCanonicalUrl());
      return;
    } else {
      // 更新・ブラウザの戻る・外部から渡された訪問は、最初から
      synthWork.clear();
      if (externalReturn) sourceState.externalReturn = externalReturn;
      history.replaceState({}, "", buildCanonicalUrl());
      return;
    }

    if (externalReturn) sourceState.externalReturn = externalReturn;

    // target="profile"は人物、"outfit1"は服（他画面と共通の命名）
    // 新しく選んだ画像は、位置・大きさを初期値から始める（view を空にする）
    if (imageId && target === "profile") {
      sourceState.person.sourceId = imageId;
      sourceState.person.sharedUrl = sharedUrl || null;
      sourceState.person.view = null;
    } else if (imageId && target === "outfit1") {
      sourceState.cloth.sourceId = imageId;
      sourceState.cloth.sharedUrl = sharedUrl || null;
      sourceState.cloth.view = null;
    }

    history.replaceState({}, "", buildCanonicalUrl());
  }

  async function initFromUrl() {
    parseInitialParams();

    let ok = true;
    if (sourceState.person.sourceId) ok = await loadFromSource("person", sourceState.person);
    if (ok && sourceState.cloth.sourceId) ok = await loadFromSource("cloth", sourceState.cloth);

    if (!ok) {
      // 復元できない画像があった：安全に初期状態へ戻す（作業状態だけを消す。V2は触らない）
      console.error("simple-synthesis: 途中の作業を復元できなかったため、初期状態に戻します。");
      workFinished = true; // 再読み込みの前に、古い状態を書き戻さないようにする
      synthWork.clear();
      window.location.reload();
      return;
    }

    // 保存してあった位置・拡大縮小を戻す
    ["person", "cloth"].forEach((name) => {
      const l = layers[name];
      const v = sourceState[name].view;
      if (!l || !v) return;
      if (![v.x, v.y, v.pctW, v.pctH].every(Number.isFinite)) return;
      l.x = v.x;
      l.y = v.y;
      l.pctW = v.pctW;
      l.pctH = v.pctH;
      clampScale(l);
    });

    // 途中まで進んでいた段階（人物 → 服 → 完成）を戻す。画像が足りないときは、進める所までにする
    let st = restoreStage.stage;
    if (st === "done" && !(layers.person && layers.cloth)) st = "cloth";
    if (st === "cloth" && !layers.person) st = "person";
    preDoneViews = st === "done" ? restoreStage.preDoneViews : null;
    setStage(st);

    progressReady = true;
    saveProgress();
  }

  // ---------------------------------------------------------------
  // Layer selection
  // ---------------------------------------------------------------

  // シンプル合成は「人物を操作」「服を操作」の切り替えを使わない。
  // 動かせるのは、今の段階の画像だけ（人物の段階＝人物、服の段階＝服、完成＝どちらも動かない）。

  const stepOkBtn = document.getElementById("stepOkBtn");
  const stepOkLabel = document.getElementById("stepOkLabel");
  const stepOkDot = document.getElementById("stepOkDot");
  const stepBackBtn = document.getElementById("stepBackBtn");
  const stepHint = document.getElementById("stepHint");
  const clothLunaBtn = document.getElementById("clothLunaBtn");
  const clothLockNote = document.getElementById("clothLockNote");
  const stageHintEl = document.querySelector(".stage-hint");
  const STAGE_HINT_MOVE = stageHintEl ? stageHintEl.textContent : "";

  // 段階に合わせて、ボタン・説明・スライダーの表示を整える
  function updateStepUi() {
    const isPerson = stage === "person";
    const isCloth = stage === "cloth";
    const isDone = stage === "done";

    // 服は「人物OK」のあとで選べる
    clothLunaBtn.disabled = isPerson;
    if (clothLockNote) clothLockNote.hidden = !isPerson;

    // OK：その段階の画像が入ってから出す。完成では出さない
    if (isPerson) {
      stepOkLabel.textContent = "人物OK";
      stepOkDot.className = "dot dot-person";
      stepOkBtn.hidden = !layers.person;
    } else if (isCloth) {
      stepOkLabel.textContent = "服OK";
      stepOkDot.className = "dot dot-cloth";
      stepOkBtn.hidden = !layers.cloth;
    } else {
      stepOkBtn.hidden = true;
    }
    stepBackBtn.hidden = isPerson || workFinished;

    // 説明
    if (isPerson) {
      stepHint.textContent = layers.person
        ? "① 人物の位置と大きさを合わせて「人物OK」を押してね"
        : "① まず人物の写真を入れてね";
    } else if (isCloth) {
      stepHint.textContent = layers.cloth
        ? "② 服を動かして人物に合わせて「服OK」を押してね（人物は動かないよ）"
        : "② 服の写真をルナから選んでね";
    } else {
      stepHint.textContent = workFinished ? "" : "③ 完成！ SAVEで保存してね（直すときは「戻る」）";
    }
    if (stageHintEl) stageHintEl.textContent = isDone ? "完成した位置で固定しています" : STAGE_HINT_MOVE;

    // 大きさのスライダー・±ボタンは、動かせる画像があるときだけ使える
    const canAdjust = !!activeState();
    [scaleSlider, widthSlider, heightSlider].forEach((el) => { el.disabled = !canAdjust; });
    document.querySelectorAll(".step-btn").forEach((el) => { el.disabled = !canAdjust; });

    // SAVE は完成の段階だけ
    if (isDone) {
      saveBtn.style.display = "block";
      if (!saving) saveBtn.disabled = false;
    } else {
      saveBtn.style.display = "none";
      saveBtn.disabled = true;
    }
  }

  // 段階を切り替える
  function setStage(next) {
    stage = next;
    outfitsLocked = next === "done";   // 完成のときだけ、首元・襟元の自動なじませをかける
    activeLayer = next === "person" ? "person" : (next === "cloth" ? "cloth" : null);  // 完成では点線の枠も出さない
    syncSlidersToActive();
    updateStepUi();
    draw();
  }

  // 人物と服をまとめて、画面の真ん中に寄せ、画面にちょうど収まる大きさにする（2枚の位置関係は変えない）
  const DONE_FIT_RATIO = 0.92; // 画面の何%に収めるか（少しだけ余白を残す）
  function centerAndFitTogether() {
    const states = [layers.person, layers.cloth].filter(Boolean);
    if (!states.length) return;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    states.forEach((s) => {
      const { w, h } = currentSize(s);
      minX = Math.min(minX, s.x - w / 2);
      minY = Math.min(minY, s.y - h / 2);
      maxX = Math.max(maxX, s.x + w / 2);
      maxY = Math.max(maxY, s.y + h / 2);
    });
    const bw = maxX - minX, bh = maxY - minY;
    if (!(bw > 0 && bh > 0)) return;
    let f = Math.min((CANVAS_W * DONE_FIT_RATIO) / bw, (CANVAS_H * DONE_FIT_RATIO) / bh);
    // 大きさの上限・下限（10〜300%）を超えない範囲にとどめる（2枚の比率がくずれないように、同じ倍率をかける）
    states.forEach((s) => {
      f = Math.min(f, MAX_PCT / s.pctW, MAX_PCT / s.pctH);
      f = Math.max(f, MIN_PCT / s.pctW, MIN_PCT / s.pctH);
    });
    const bcx = (minX + maxX) / 2, bcy = (minY + maxY) / 2;
    states.forEach((s) => {
      s.pctW *= f;
      s.pctH *= f;
      s.x = CANVAS_W / 2 + (s.x - bcx) * f;
      s.y = CANVAS_H / 2 + (s.y - bcy) * f;
    });
  }

  stepOkBtn.addEventListener("click", () => {
    if (stage === "person") {
      if (!layers.person) return;
      setStage("cloth");
    } else if (stage === "cloth") {
      if (!layers.person || !layers.cloth) return;
      preDoneViews = { person: currentView("person"), cloth: currentView("cloth") };
      centerAndFitTogether();
      setStage("done");
    }
    saveProgress();
  });

  stepBackBtn.addEventListener("click", () => {
    if (workFinished) return;
    if (stage === "done") {
      // 自動で真ん中に寄せる前の位置・大きさに戻す
      if (preDoneViews) {
        ["person", "cloth"].forEach((name) => {
          const l = layers[name], v = preDoneViews[name];
          if (!l || !v || ![v.x, v.y, v.pctW, v.pctH].every(Number.isFinite)) return;
          l.x = v.x; l.y = v.y; l.pctW = v.pctW; l.pctH = v.pctH;
        });
      }
      preDoneViews = null;
      setStage("cloth");
    } else if (stage === "cloth") {
      setStage("person");
    }
    saveProgress();
  });

  // ---------------------------------------------------------------
  // Sliders
  // ---------------------------------------------------------------

  const scaleSlider = document.getElementById("scaleSlider");
  const widthSlider = document.getElementById("widthSlider");
  const heightSlider = document.getElementById("heightSlider");
  const scaleValue = document.getElementById("scaleValue");
  const widthValue = document.getElementById("widthValue");
  const heightValue = document.getElementById("heightValue");

  function activeState() {
    return activeLayer ? layers[activeLayer] : null;   // 完成の段階では、どちらも動かさない
  }

  // OK後（人物・服を固定）は、この2つをまとめて同時に動かす
  function groupStates() {
    return [layers.person, layers.cloth].filter(Boolean);
  }

  // 今、ドラッグ・ピンチの対象にすべきものを返す。
  // OK前は選んでいるレイヤーだけ、OK後は人物＋服の両方。
  function targetStates() {
    // シンプル合成：完成の段階は完全に固定（まとめて動かすこともしない）。それ以外は今の段階の画像だけ
    if (stage === "done") return [];
    return [activeState()].filter(Boolean);
  }

  function syncSlidersToActive() {
    const state = activeState();
    const pctW = state ? Math.round(state.pctW) : 100;
    const pctH = state ? Math.round(state.pctH) : 100;

    widthSlider.value = pctW;
    heightSlider.value = pctH;
    scaleSlider.value = Math.round((pctW + pctH) / 2);

    widthValue.textContent = pctW + "%";
    heightValue.textContent = pctH + "%";
    scaleValue.textContent = scaleSlider.value + "%";
  }

  scaleSlider.addEventListener("input", () => {
    const state = activeState();
    if (!state) return;
    const v = Number(scaleSlider.value);
    state.pctW = v;
    state.pctH = v;
    normalize(state);
    syncSlidersToActive();
    draw();
  });

  widthSlider.addEventListener("input", () => {
    const state = activeState();
    if (!state) return;
    state.pctW = Number(widthSlider.value);
    normalize(state);
    syncSlidersToActive();
    draw();
  });

  heightSlider.addEventListener("input", () => {
    const state = activeState();
    if (!state) return;
    state.pctH = Number(heightSlider.value);
    normalize(state);
    syncSlidersToActive();
    draw();
  });

  document.querySelectorAll(".step-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const state = activeState();
      if (!state) return;
      const dir = Number(btn.dataset.dir);
      const step = 5;
      state.pctW += dir * step;
      state.pctH += dir * step;
      normalize(state);
      syncSlidersToActive();
      draw();
    });
  });

  // ---------------------------------------------------------------
  // Advanced (width/height) collapsible section
  // ---------------------------------------------------------------

  const advToggle = document.getElementById("advToggle");
  const advBody = document.getElementById("advBody");

  advToggle.addEventListener("click", () => {
    const expanded = advToggle.getAttribute("aria-expanded") === "true";
    advToggle.setAttribute("aria-expanded", String(!expanded));
    advBody.classList.toggle("open", !expanded);
  });

  // ---------------------------------------------------------------
  // Drag to move + pinch to zoom
  // (pointer events unify mouse / touch / pen; multi-touch is
  // tracked manually via activePointers to support pinch)
  // ---------------------------------------------------------------

  const activePointers = new Map();
  let dragging = false;
  let dragStartX = 0;
  let dragStartY = 0;
  let stateStartX = 0;
  let stateStartY = 0;

  let pinchStartDist = 0;
  let pinchStartPctW = 100;
  let pinchStartPctH = 100;

  // グループ操作（OK後、人物＋服をまとめて動かす）用
  let groupDragStart = null;
  let groupZoomCenter = null;
  let groupZoomStart = null;

  function groupBoundsCenter(states) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    states.forEach((s) => {
      const { w, h } = currentSize(s);
      minX = Math.min(minX, s.x - w / 2);
      minY = Math.min(minY, s.y - h / 2);
      maxX = Math.max(maxX, s.x + w / 2);
      maxY = Math.max(maxY, s.y + h / 2);
    });
    return { x: (minX + maxX) / 2, y: (minY + maxY) / 2 };
  }

  function canvasPoint(evt) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = CANVAS_W / rect.width;
    const scaleY = CANVAS_H / rect.height;
    return {
      x: (evt.clientX - rect.left) * scaleX,
      y: (evt.clientY - rect.top) * scaleY
    };
  }

  function pointDistance(a, b) {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  canvas.addEventListener("pointerdown", (evt) => {
    const states = targetStates();
    if (!states.length) return;
    const state = states[0]; // 移動量の基準は先頭のstateを使う（他も同じ分だけ動かす）

    canvas.setPointerCapture(evt.pointerId);
    const p = canvasPoint(evt);
    activePointers.set(evt.pointerId, p);

    if (activePointers.size === 1) {
      dragging = true;
      dragStartX = p.x;
      dragStartY = p.y;
      stateStartX = state.x;
      stateStartY = state.y;
      // グループ操作の場合、各stateの開始位置も個別に覚えておく
      groupDragStart = states.map((s) => ({ x: s.x, y: s.y }));
    } else if (activePointers.size === 2) {
      // second finger landed: switch from pan to pinch-zoom
      dragging = false;
      const pts = Array.from(activePointers.values());
      pinchStartDist = pointDistance(pts[0], pts[1]);
      pinchStartPctW = state.pctW;
      pinchStartPctH = state.pctH;
      // グループ操作の場合、拡大縮小の基準中心とその時点の各stateを覚えておく
      if (outfitsLocked) {
        groupZoomCenter = groupBoundsCenter(states);
        groupZoomStart = states.map((s) => ({ x: s.x, y: s.y, pctW: s.pctW, pctH: s.pctH }));
      }
    }
  });

  canvas.addEventListener("pointermove", (evt) => {
    if (!activePointers.has(evt.pointerId)) return;
    const states = targetStates();
    if (!states.length) return;

    const p = canvasPoint(evt);
    activePointers.set(evt.pointerId, p);

    if (activePointers.size >= 2) {
      const pts = Array.from(activePointers.values());
      const dist = pointDistance(pts[0], pts[1]);
      if (pinchStartDist > 0) {
        const ratio = dist / pinchStartDist;

        if (outfitsLocked && groupZoomCenter && groupZoomStart) {
          // まとめて、共通の中心を基準に拡大縮小する
          states.forEach((s, i) => {
            const start = groupZoomStart[i];
            s.pctW = start.pctW * ratio;
            s.pctH = start.pctH * ratio;
            clampScale(s);
            const relX = start.x - groupZoomCenter.x;
            const relY = start.y - groupZoomCenter.y;
            s.x = groupZoomCenter.x + relX * ratio;
            s.y = groupZoomCenter.y + relY * ratio;
          });
        } else {
          const state = states[0];
          state.pctW = pinchStartPctW * ratio;
          state.pctH = pinchStartPctH * ratio;
          normalize(state);
          syncSlidersToActive();
        }
      }
    } else if (dragging) {
      const dx = (p.x - dragStartX);
      const dy = (p.y - dragStartY);
      states.forEach((s, i) => {
        const start = (outfitsLocked && groupDragStart) ? groupDragStart[i] : { x: stateStartX, y: stateStartY };
        s.x = start.x + dx;
        s.y = start.y + dy;
        if (!outfitsLocked) clampPosition(s);
      });
    }

    draw();
  });

  function releasePointer(evt) {
    activePointers.delete(evt.pointerId);
    if (canvas.hasPointerCapture && canvas.hasPointerCapture(evt.pointerId)) {
      canvas.releasePointerCapture(evt.pointerId);
    }

    const state = activeState();
    if (activePointers.size === 1 && state) {
      // one finger still down after a pinch: resume panning from here
      const [p] = Array.from(activePointers.values());
      dragging = true;
      dragStartX = p.x;
      dragStartY = p.y;
      stateStartX = state.x;
      stateStartY = state.y;
    } else {
      dragging = false;
    }
  }

  canvas.addEventListener("pointerup", releasePointer);
  canvas.addEventListener("pointercancel", releasePointer);
  canvas.addEventListener("pointerleave", (evt) => {
    if (activePointers.has(evt.pointerId)) releasePointer(evt);
  });

  // ---------------------------------------------------------------
  // Wheel to zoom (desktop mouse)
  // ---------------------------------------------------------------

  canvas.addEventListener(
    "wheel",
    (evt) => {
      const states = targetStates();
      if (!states.length) return;
      evt.preventDefault();

      const factor = evt.deltaY < 0 ? 1.05 : 0.95;

      if (outfitsLocked) {
        const center = groupBoundsCenter(states);
        states.forEach((s) => {
          s.pctW *= factor;
          s.pctH *= factor;
          clampScale(s);
          const relX = s.x - center.x;
          const relY = s.y - center.y;
          s.x = center.x + relX * factor;
          s.y = center.y + relY * factor;
        });
      } else {
        const state = states[0];
        state.pctW *= factor;
        state.pctH *= factor;
        normalize(state);
        syncSlidersToActive();
      }
      draw();
    },
    { passive: false }
  );

  // ---------------------------------------------------------------
  // Keyboard nudge (physical keyboard, when available)
  // ---------------------------------------------------------------

  const ARROW_KEYS = {
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0]
  };

  window.addEventListener("keydown", (evt) => {
    const delta = ARROW_KEYS[evt.key];
    if (!delta) return;
    const states = targetStates();
    if (!states.length) return;

    const tag = document.activeElement && document.activeElement.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA") return;

    evt.preventDefault();
    const step = evt.shiftKey ? 10 : 2;
    states.forEach((state) => {
      state.x += delta[0] * step;
      state.y += delta[1] * step;
      if (!outfitsLocked) clampPosition(state);
    });
    draw();
  });

  // ---------------------------------------------------------------
  // Reset
  // ---------------------------------------------------------------

  document.getElementById("resetBtn").addEventListener("click", () => {
    if (workFinished) return;
    if (initial.person) layers.person = cloneState(initial.person);
    if (initial.cloth) layers.cloth = cloneState(initial.cloth);
    // 最初の状態＝人物の段階から（OK済みでも、固定を外してやり直せる）
    preDoneViews = null;
    setStage("person");
    saveProgress();
  });

  // ---------------------------------------------------------------
  // 確定OK：ノーマル合成と同じく、OKを押すと
  // 首元・襟元の自動なじませがかかり、SAVEが使えるようになる
  // ---------------------------------------------------------------

  const confirmBtn = document.getElementById("confirmBtn");
  const saveBtn = document.getElementById("saveBtn");

  // OK後の表示にする（OKを押したときと、途中から復元するときの両方で使う）
  function applyLockedUi() {
    outfitsLocked = true;
    confirmBtn.style.display = "none";
    saveBtn.style.display = "block";
    saveBtn.disabled = false;

    // OK後は人物・服を固定してまとめて操作するため、
    // 個別選択用のレイヤー切替は不要になる
    const layerSwitchEl = document.querySelector(".layer-switch");
    if (layerSwitchEl) layerSwitchEl.style.display = "none";

    // 服が確定したこのタイミングで、首元・襟元の自動なじませをかける
    draw();
  }

  // 旧OKボタンは隠してある（押せない）。念のため、押されても何もしない
  confirmBtn.addEventListener("click", () => {});

  // ---------------------------------------------------------------
  // Save（合成済みとしてルナのストレージへ保存）
  // ---------------------------------------------------------------

  const saveStatusMessage = document.getElementById("saveStatusMessage");
  const finalPreviewWrap = document.getElementById("finalPreviewWrap");
  const finalPreviewImg = document.getElementById("finalPreviewImg");
  let saving = false;
  // シンプル合成の状態。lastSavedCompositeId は、このSaveで新ストレージへ
  // compositeとして保存できた場合の、その画像固有のV2 ID（保存できていなければnull）。
  // 今後DressUpからミラールームへ渡すため、window.simpleSynthesisState から参照できるようにする。
  const synthesisState = { lastSavedCompositeId: null };
  window.simpleSynthesisState = synthesisState;

  // 選択中のレイヤーを示す点線の枠は、保存する画像には含めない。
  // 人物canvas→服canvasの順で1枚に合成する（服への自動なじませもそのまま反映される）。
  function compositeToDataUrl() {
    const out = document.createElement("canvas");
    out.width = CANVAS_W;
    out.height = CANVAS_H;
    const octx = out.getContext("2d");

    [layers.person].forEach((state) => {
      if (!state) return;
      const { w, h } = currentSize(state);
      octx.drawImage(state.img, state.x - w / 2, state.y - h / 2, w, h);
    });
    // 服は、首元・襟元の自動なじませの結果を反映するため、
    // stateから描き直さず、今のclothCanvasをそのまま重ねる
    octx.drawImage(clothCanvas, 0, 0);

    // PNGで保存する（JPEGだと、人物と服の周りの透明な部分が黒くなるため。ノーマル合成と同じ形式）
    return out.toDataURL("image/png");
  }

  saveBtn.addEventListener("click", async () => {
    if (saving || !outfitsLocked || !layers.person || !layers.cloth) return;
    saving = true;
    saveBtn.disabled = true;
    try {
      const dataUrl = compositeToDataUrl();

      // 新ストレージ：このSaveで生成した完成画像(dataUrl)を、
      // そのまま新ストレージ(MirrorStorageV2)へcompositeとして1回だけ保存する。
      // 有効なIDが得られた場合だけをSave成功として扱い、
      // 新ストレージが存在しない／保存に失敗した／IDが取得できなかった
      // 場合は保存成功として扱わず、成功時の画面表示（プレビュー表示）は行わない。
      synthesisState.lastSavedCompositeId = null;
      let saveError = null; // 保存枚数の上限などで保存できなかったときの理由
      try {
        if (window.MirrorStorageV2 && typeof window.MirrorStorageV2.registerComposite === "function") {
          const savedV2 = await window.MirrorStorageV2.registerComposite(dataUrl);
          if (savedV2 && savedV2.id) {
            synthesisState.lastSavedCompositeId = savedV2.id;
          } else {
            console.error("simple-synthesis: 新ストレージ(MirrorStorageV2)への保存結果から画像IDを取得できませんでした。");
          }
        } else {
          console.error("simple-synthesis: window.MirrorStorageV2 が見つからず、新ストレージへの保存ができませんでした。");
        }
      } catch (e2) {
        console.error("simple-synthesis: 新ストレージ(MirrorStorageV2)への保存に失敗しました:", e2);
        saveError = e2;
      }

      if (!synthesisState.lastSavedCompositeId) {
        if (saveError && saveError.code === "LIMIT_REACHED") {
          // 保存枚数の上限に達しているときは、その理由をそのまま伝える（合成の画面はそのまま残る）
          saveStatusMessage.textContent = "保存できませんでした（上限）";
          alert(saveError.message);
        } else {
          saveStatusMessage.textContent = "保存に失敗しました";
        }
      } else {
        saveStatusMessage.textContent = "ストレージへ保存しました";
        finalPreviewImg.src = dataUrl;
        finalPreviewWrap.style.display = "block";

        // 完成して、V2へ保存できた：作業は終わったので、作業状態を片づける
        // （次に開いたときに、終わった作業の途中が復元されないようにする。V2の画像は消さない）
        workFinished = true;
        clearTimeout(saveTimer);
        synthWork.clear();
        updateStepUi();   // 保存が終わったら「戻る」を消す
      }
    } catch (e) {
      console.error("simple-synthesis: 保存に失敗しました:", e);
      saveStatusMessage.textContent = "保存に失敗しました";
    }
    saving = false;
    saveBtn.disabled = stage !== "done";
  });

  // ---------------------------------------------------------------
  // Initial paint
  // ---------------------------------------------------------------

  updateAcquireChecks();
  updateConfirmEnabled();
  setStage("person");
  initFromUrl();
})();
