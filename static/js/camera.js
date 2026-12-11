/* ============================================================
   camera.js
   ------------------------------------------------------------
   疑似スマホの「カメラ」アプリ。
   ・撮影モード：カメラで写真を撮り、共通ストレージへ保存する
   ・QRモード：QRコードを読み取って内容を表示する

   画像の実データは一切ここに保存せず、保存は必ず
   window.MirrorStorageV2（mirror-storage-v2.js）を通して行う。
   ============================================================ */

(function () {
  "use strict";

  const video = document.getElementById("cameraVideo");
  const viewfinder = document.getElementById("viewfinder");
  const viewfinderWrapper = document.getElementById("viewfinderWrapper");
  const typeChoice = document.getElementById("typeChoice");
  const typeBadge = document.getElementById("typeBadge");
  const typeBadgeText = document.getElementById("typeBadgeText");
  const typeChangeBtn = document.getElementById("typeChangeBtn");
  const flipBtn = document.getElementById("flipCameraBtn");
  const qrFrame = document.getElementById("qrFrame");
  const qrHint = document.getElementById("qrHint");
  const errorState = document.getElementById("cameraErrorState");
  const errorText = document.getElementById("cameraErrorText");
  const retryBtn = document.getElementById("cameraRetryBtn");
  const shutterRow = document.getElementById("shutterRow");
  const shutterBtn = document.getElementById("shutterBtn");
  const capturePreview = document.getElementById("capturePreview");
  const capturedImg = document.getElementById("capturedImg");
  const retakeBtn = document.getElementById("retakeBtn");
  const saveCapturedBtn = document.getElementById("saveCapturedBtn");
  const qrResultPanel = document.getElementById("qrResultPanel");
  const qrResultText = document.getElementById("qrResultText");
  const qrRescanBtn = document.getElementById("qrRescanBtn");
  const qrOpenBtn = document.getElementById("qrOpenBtn");

  const params = new URLSearchParams(window.location.search);
  const pickTarget = params.get("target");
  const returnUrl = params.get("return");

  const state = {
    mode: "photo",          // "photo" | "qr"
    facingMode: "user",
    stream: null,
    scanning: false,
    scanHandle: null,
    capturedDataUrl: null,
    fixedType: null,        // 種類が決まっているときの "person" / "clothing"
                            //（合成から呼ばれた場合は呼び出し元が決める。通常撮影では最初の選択で決める）
    askType: !returnUrl,    // true：通常のカメラ（最初に「人物を撮影／服を撮影」を選ばせる）
    saving: false,
    // 呼び出し元（合成アプリなど）から開かれた場合、撮影後にそこへ戻る
    pickMode: !!returnUrl,
    pickTarget: pickTarget || "profile",
    returnUrl: returnUrl || null
  };

  /* ---------------- 30分ルール ----------------
     カメラが動いている間と、撮った写真が画面に残っている間は「作業中」。
     最後に触ってから30分たつと、画面を開き直す（写真が消え、カメラも止まる）。
     保存済みの写真・ログインは消えない。部品（synthesis-work-state.js）が無い画面では何もしない。 */
  const WORK_KEY = "cameraWork";
  const work = window.SynthesisWorkState
    ? window.SynthesisWorkState.create({ name: "camera", keys: [WORK_KEY] })
    : null;
  function markWork(on) {
    try {
      if (on) sessionStorage.setItem(WORK_KEY, "1");
      else sessionStorage.removeItem(WORK_KEY);
    } catch (e) { /* 使えない環境では、30分ルールだけ働かない */ }
  }

  function showToast(msg, success) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.toggle("success", !!success);
    t.classList.add("show");
    clearTimeout(showToast._t);
    // 保存できたときのお知らせは、読み切れるよう長めに出す
    showToast._t = setTimeout(() => t.classList.remove("show"), success ? 3600 : 1800);
  }

  /* ---------------- 最初の選択（人物を撮影／服を撮影） ---------------- */

  // 選択画面を出すのは、通常のカメラで、スナップ撮影モードで、まだ種類を選んでいないときだけ
  function isChoosingType() {
    return state.mode === "photo" && state.askType && !state.fixedType;
  }

  function applyTypeUI() {
    const choosing = isChoosingType();
    typeChoice.style.display = choosing ? "flex" : "none";
    viewfinderWrapper.style.display = choosing ? "none" : "";
    if (choosing) {
      shutterRow.style.display = "none";
      capturePreview.classList.remove("show");
    }
    const showBadge = state.mode === "photo" && state.askType && !!state.fixedType;
    typeBadge.style.display = showBadge ? "flex" : "none";
    if (showBadge) {
      typeBadgeText.textContent = state.fixedType === "person" ? "人物を撮影中" : "服を撮影中";
    }
  }

  function chooseType(type) {
    state.fixedType = type === "person" ? "person" : "clothing";
    applyTypeUI();
    shutterRow.style.display = "flex";
    if (!state.stream) startCamera();   // 選んでからカメラを起動する
  }

  function resetTypeChoice() {
    state.fixedType = null;
    clearCapture();
    capturePreview.classList.remove("show");
    markWork(false);   // 最初の選択に戻ったら「作業中」ではない
    applyTypeUI();
  }

  /* ---------------- カメラの起動/停止 ---------------- */

  function stopStream() {
    if (state.stream) {
      state.stream.getTracks().forEach((track) => track.stop());
      state.stream = null;
    }
    state.scanning = false;
    if (state.scanHandle) {
      cancelAnimationFrame(state.scanHandle);
      state.scanHandle = null;
    }
  }

  async function startCamera() {
    stopStream();
    errorState.classList.remove("show");

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showCameraError("このブラウザではカメラを使用できません。");
      return;
    }

    try {
      state.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: state.facingMode },
        audio: false
      });
      video.srcObject = state.stream;
      await video.play();
      markWork(true);
      viewfinder.style.setProperty("--mirror", state.facingMode === "user" ? "-1" : "1");

      if (state.mode === "qr") startQrScanning();
    } catch (e) {
      console.error("camera.js: カメラの起動に失敗しました:", e);
      showCameraError(
        e && e.name === "NotAllowedError"
          ? "カメラの使用が許可されていません。ブラウザの設定を確認してください。"
          : "カメラを起動できませんでした。"
      );
    }
  }

  function showCameraError(msg) {
    errorText.textContent = msg;
    errorState.classList.add("show");
  }

  /* ---------------- モード切り替え ---------------- */

  function setMode(mode) {
    state.mode = mode;
    capturePreview.classList.remove("show");
    qrResultPanel.classList.remove("show");
    clearCapture();   // モードを切り替えたとき、撮りかけの写真は残さない

    document.querySelectorAll('[data-action="mode"]').forEach((btn) => {
      btn.dataset.active = String(btn.dataset.value === mode);
    });

    if (mode === "qr") {
      qrFrame.style.display = "block";
      qrHint.style.display = "block";
      shutterRow.style.display = "none";
      if (state.stream) startQrScanning();
      else startCamera();   // 最初の選択の前にQRへ来た場合は、ここでカメラを起動する
    } else {
      qrFrame.style.display = "none";
      qrHint.style.display = "none";
      shutterRow.style.display = "flex";
      state.scanning = false;
      if (state.scanHandle) {
        cancelAnimationFrame(state.scanHandle);
        state.scanHandle = null;
      }
    }
    applyTypeUI();
  }

  /* ---------------- QR読み取り ---------------- */

  const qrCanvas = document.createElement("canvas");
  const qrCtx = qrCanvas.getContext("2d");

  function startQrScanning() {
    if (!state.stream) return;
    state.scanning = true;
    qrResultPanel.classList.remove("show");
    state.scanHandle = requestAnimationFrame(scanQrFrame);
  }

  function scanQrFrame() {
    if (!state.scanning) return;

    if (video.readyState === video.HAVE_ENOUGH_DATA && window.jsQR) {
      qrCanvas.width = video.videoWidth;
      qrCanvas.height = video.videoHeight;
      qrCtx.drawImage(video, 0, 0, qrCanvas.width, qrCanvas.height);
      const imageData = qrCtx.getImageData(0, 0, qrCanvas.width, qrCanvas.height);
      const code = window.jsQR(imageData.data, imageData.width, imageData.height, {
        inversionAttempts: "dontInvert"
      });
      if (code && code.data) {
        state.scanning = false;
        handleQrResult(code.data);
        return;
      }
    }
    state.scanHandle = requestAnimationFrame(scanQrFrame);
  }

  function handleQrResult(text) {
    qrResultText.textContent = text;
    qrResultPanel.classList.add("show");

    const looksLikeUrl = /^https?:\/\//i.test(text.trim());
    qrOpenBtn.style.display = looksLikeUrl ? "block" : "none";
    qrOpenBtn.onclick = looksLikeUrl ? () => { window.location.href = text.trim(); } : null;
  }

  /* ---------------- 撮影 ---------------- */

  const captureCanvas = document.createElement("canvas");

  function resizeToDataUrl(sourceCanvas, maxDim, quality) {
    let { width, height } = sourceCanvas;
    if (Math.max(width, height) > maxDim) {
      const scale = maxDim / Math.max(width, height);
      width = Math.round(width * scale);
      height = Math.round(height * scale);
    }
    const out = document.createElement("canvas");
    out.width = width;
    out.height = height;
    out.getContext("2d").drawImage(sourceCanvas, 0, 0, width, height);
    return out.toDataURL("image/jpeg", quality);
  }

  function capturePhoto() {
    if (!state.stream || video.readyState < video.HAVE_CURRENT_DATA) return;

    captureCanvas.width = video.videoWidth;
    captureCanvas.height = video.videoHeight;
    const ctx = captureCanvas.getContext("2d");

    // 前面カメラのときはプレビューと同じ向き（鏡像）で保存する
    if (state.facingMode === "user") {
      ctx.translate(captureCanvas.width, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(video, 0, 0, captureCanvas.width, captureCanvas.height);

    state.capturedDataUrl = resizeToDataUrl(captureCanvas, 1400, 0.88);
    capturedImg.src = state.capturedDataUrl;
    resetPreviewButtons();
    capturePreview.classList.add("show");
    shutterRow.style.display = "none";
    markWork(true);
  }

  // プレビュー直後は「撮り直す」と「OK」だけ。種類の選択は OK を押してから出す
  function resetPreviewButtons() {
    document.getElementById("typeSelectRow").style.display = "none";
    saveCapturedBtn.style.display = "";
  }

  // カメラ内の一時データ（撮った写真）をすべて消す。ストレージに保存済みの写真には触れない。
  // 呼ぶのは「保存の成功を確認したあと」か「撮り直す／選び直すとき」だけ。
  function clearCapture() {
    state.capturedDataUrl = null;          // 撮影した写真データ
    capturedImg.removeAttribute("src");    // プレビュー画像を残さない
    captureCanvas.width = 0;               // 撮影に使った作業用の画像も空にする
    captureCanvas.height = 0;
    resetPreviewButtons();                 // 「OK」を押した状態（撮影確定）を解除する
  }

  function retake() {
    clearCapture();
    capturePreview.classList.remove("show");
    shutterRow.style.display = "flex";
  }

  async function saveCapturedPhoto(type) {
    if (!state.capturedDataUrl || state.saving) return;
    const V2 = window.MirrorStorageV2;
    if (!V2 || typeof V2.registerPerson !== "function" || typeof V2.registerOutfit !== "function") {
      showToast("ストレージに接続できませんでした");
      return;
    }
    state.saving = true;
    saveCapturedBtn.disabled = true;
    try {
      // 撮影時に選んだ種類で、新ストレージ(V2)の人物／服のどちらかに登録する
      // （種類は登録時に決まり、あとから変わらない。旧 "clothing" は V2 では "outfit"）
      const isPerson = type === "person";
      const extra = {
        sourceApp: "camera",
        label: isPerson ? "カメラで撮影（人物）" : "カメラで撮影（服）"
      };
      const saved = isPerson
        ? await V2.registerPerson(state.capturedDataUrl, extra)
        : await V2.registerOutfit(state.capturedDataUrl, extra);
      if (!saved || !saved.id) {
        throw new Error("新ストレージへの登録でIDが得られませんでした");
      }

      if (state.pickMode && state.returnUrl) {
        // 呼び出し元（合成アプリなど）へ、撮った写真を持って戻る
        const sep = state.returnUrl.includes("?") ? "&" : "?";
        window.location.href =
          state.returnUrl + sep + "imageId=" + encodeURIComponent(saved.id) +
          "&target=" + encodeURIComponent(state.pickTarget);
        return;
      }

      // 保存できたことを確認してから案内を出す。選んだ種類は変えず、続けて撮影できる
      showToast("写真を保存しました。ルナ案内所で確認してね！", true);
      retake();
    } catch (e) {
      console.error("camera.js: 保存に失敗しました:", e);
      // 保存枚数の上限に達しているときは、その理由をそのまま伝える（撮った写真は画面に残る）
      if (e && e.code === "LIMIT_REACHED") alert(e.message);
      else showToast("保存に失敗しました");
    }
    state.saving = false;
    saveCapturedBtn.disabled = false;
  }

  /* ---------------- イベント ---------------- */

  document.querySelectorAll('[data-action="mode"]').forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.value));
  });

  // 種類を選ぶボタン：押した時点でその種類で保存する
  document.querySelectorAll('[data-action="save-as"]').forEach((btn) => {
    btn.addEventListener("click", () => saveCapturedPhoto(btn.dataset.value));
  });

  // 最初の選択：「人物を撮影」「服を撮影」
  document.querySelectorAll('[data-action="choose-type"]').forEach((btn) => {
    btn.addEventListener("click", () => chooseType(btn.dataset.value));
  });
  // 撮影中の種類を選び直す
  typeChangeBtn.addEventListener("click", resetTypeChoice);

  flipBtn.addEventListener("click", () => {
    state.facingMode = state.facingMode === "user" ? "environment" : "user";
    startCamera();
  });

  retryBtn.addEventListener("click", startCamera);
  shutterBtn.addEventListener("click", capturePhoto);
  retakeBtn.addEventListener("click", retake);
  saveCapturedBtn.addEventListener("click", () => {
    if (!state.capturedDataUrl || state.saving) return;
    if (state.fixedType) {
      // 種類が決まっている（合成から呼ばれた）場合は、そのまま保存して戻る
      saveCapturedPhoto(state.fixedType);
    } else {
      // 単体で開いた場合：OK のあとに、人物／服を必ず選ばせる
      saveCapturedBtn.style.display = "none";
      document.getElementById("typeSelectRow").style.display = "flex";
    }
  });
  qrRescanBtn.addEventListener("click", () => {
    qrResultPanel.classList.remove("show");
    startQrScanning();
  });

  window.addEventListener("beforeunload", stopStream);

  // 戻るボタンなどで、前の状態のまま復元されたときも、最初の選択に戻す（通常のカメラのみ）
  window.addEventListener("pageshow", (e) => {
    if (!e.persisted || !state.askType) return;
    stopStream();
    state.fixedType = null;
    clearCapture();
    setMode("photo");
  });

  function applyPickModeUI() {
    if (!state.pickMode) return;
    // 呼び出し元が欲しい種類が分かっている場合は、選ばせずに固定する
    if (state.pickTarget === "profile") {
      state.fixedType = "person";
    } else if (state.pickTarget === "outfit" || state.pickTarget === "outfit1" || state.pickTarget === "outfit2") {
      // 服を求められているときは、服に固定する（人物として登録してしまう事故を防ぐ）
      state.fixedType = "clothing";
    }
    saveCapturedBtn.textContent = "この写真を渡す";
  }

  applyPickModeUI();
  applyTypeUI();
  if (work) work.startWatch();
  else console.warn("[camera-idle] SynthesisWorkState が見つかりません。camera.html で synthesis-work-state.js を読み込んでください。");
  // 通常のカメラは、人物／服を選んだあとにカメラを起動する（合成から呼ばれた場合はすぐ起動）
  if (!isChoosingType()) startCamera();
})();
