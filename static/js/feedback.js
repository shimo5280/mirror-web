/* ============================================================
   static/js/feedback.js
   ------------------------------------------------------------
   お問い合わせ・アンケート画面の動き。他のJSには依存しない。
   流れ：最初の画面 → アンケート（任意）→ お問い合わせ → 完了
   送信は1回だけ（ボタンを押したらすぐ無効化＋サーバー側の送信キー）。
============================================================ */
(function () {
  "use strict";

  const root = document.getElementById("fbRoot");
  if (!root) return;

  const $ = (id) => document.getElementById(id);
  const stages = { start: $("stageStart"), survey: $("stageSurvey"), inquiry: $("stageInquiry"), done: $("stageDone") };
  const questions = Array.prototype.slice.call(document.querySelectorAll(".fbQuestion"));
  const total = questions.length;
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  let nonce = root.dataset.nonce;
  let surveyCarried = false; // アンケートの回答を、お問い合わせと一緒に送るか
  let sending = false;

  function show(name) {
    Object.keys(stages).forEach(function (k) { stages[k].hidden = (k !== name); });
    window.scrollTo(0, 0);
  }

  function showError(el, msg) { el.textContent = msg; el.hidden = false; }
  function hideError(el) { el.hidden = true; el.textContent = ""; }

  // ---- アンケートの状態 ----
  function selectedChoice(q) {
    const r = q.querySelector('input[type="radio"]:checked');
    return r ? r.value : null;
  }

  function updateProgress() {
    const n = questions.filter(function (q) { return selectedChoice(q); }).length;
    $("surveyProgress").textContent = n + " / " + total + " 問に回答";
  }

  // 「不具合があった」を選んだ質問だけ、詳しい入力欄を出す
  questions.forEach(function (q) {
    q.addEventListener("change", function () {
      q.querySelector(".fbDetail").hidden = (selectedChoice(q) !== "bug");
      updateProgress();
    });
  });

  function collectAnswers() {
    const answers = {};
    questions.forEach(function (q) {
      const choice = selectedChoice(q);
      if (!choice) return;
      const item = { choice: choice };
      if (choice === "bug") item.detail = q.querySelector("textarea").value;
      answers[q.dataset.q] = item;
    });
    return answers;
  }

  function resetSurvey() {
    questions.forEach(function (q) {
      const r = q.querySelector('input[type="radio"]:checked');
      if (r) r.checked = false;
      q.querySelector("textarea").value = "";
      q.querySelector(".fbDetail").hidden = true;
    });
    updateProgress();
  }

  // ---- 送信 ----
  function send(payload, buttons, errorEl, onDone) {
    if (sending) return; // 二重送信の防止（画面側）
    sending = true;
    buttons.forEach(function (b) { b.disabled = true; });
    hideError(errorEl);
    payload.nonce = nonce;

    fetch(root.dataset.submitUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(payload)
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) { return { status: res.status, data: data }; });
    }).then(function (r) {
      if (r.data && r.data.ok) { onDone(r.data); return; }
      sending = false;
      buttons.forEach(function (b) { b.disabled = false; });
      showError(errorEl, (r.data && r.data.error) || "送信に失敗しました。もう一度お試しください。");
      // 409 = すでに送信済み（または有効期限切れ）。再送はさせない
      if (r.status === 409) buttons.forEach(function (b) { b.disabled = true; });
    }).catch(function () {
      sending = false;
      buttons.forEach(function (b) { b.disabled = false; });
      showError(errorEl, "通信に失敗しました。電波の良いところで、もう一度お試しください。");
    });
  }

  function finish(data) {
    let text = "送信しました。ご協力ありがとうございます。";
    if (data.inquiry && data.survey) text = "お問い合わせとアンケートを送信しました。ご協力ありがとうございます。";
    else if (data.inquiry) text = "お問い合わせを送信しました。ありがとうございます。";
    else if (data.survey) text = "アンケートを送信しました。ご協力ありがとうございます。";
    $("doneText").textContent = text;
    show("done");
  }

  function openInquiry() {
    $("inquiryLead").textContent = surveyCarried
      ? "アンケートの回答は、お問い合わせと一緒に送信されます。"
      : "お問い合わせの内容を入力してください。";
    show("inquiry");
  }

  // ---- ボタン ----
  $("btnStartSurvey").addEventListener("click", function () { resetSurvey(); updateProgress(); show("survey"); });

  $("btnSkipSurvey").addEventListener("click", function () { surveyCarried = false; openInquiry(); });

  $("btnSurveyToInquiry").addEventListener("click", function () {
    const err = $("surveyError");
    hideError(err);
    if (Object.keys(collectAnswers()).length === 0) {
      showError(err, "1問以上、選んでください。（答えずに進む場合は、下の「やめて、お問い合わせへ」を押してください）");
      return;
    }
    surveyCarried = true;
    openInquiry();
  });

  // 途中でやめてお問い合わせへ：ここまでの回答は破棄（送信しない）
  $("btnSurveyCancel").addEventListener("click", function () { resetSurvey(); surveyCarried = false; openInquiry(); });

  // アンケートだけ送信
  $("btnSurveyOnly").addEventListener("click", function () {
    const err = $("surveyError");
    const answers = collectAnswers();
    if (Object.keys(answers).length === 0) { showError(err, "1問以上、選んでください。"); return; }
    send({ answers: answers }, [$("btnSurveyToInquiry"), $("btnSurveyOnly"), $("btnSurveyCancel")], err, finish);
  });

  $("btnInquiryBack").addEventListener("click", function () { show(surveyCarried ? "survey" : "start"); });

  // お問い合わせ（＋持ち越したアンケート）を送信
  $("btnSend").addEventListener("click", function () {
    const err = $("inquiryError");
    const category = $("inqCategory").value;
    const body = $("inqBody").value.trim();
    if (!category) { showError(err, "お問い合わせの種類を選んでください。"); return; }
    if (!body) { showError(err, "お問い合わせの内容を入力してください。"); return; }
    const payload = { inquiry: { category: category, body: body, reply_wanted: $("inqReply").checked } };
    if (surveyCarried) payload.answers = collectAnswers();
    send(payload, [$("btnSend"), $("btnInquiryBack")], err, finish);
  });
})();
