/*
 * スマホのクローゼット：チュートリアル（使い方）
 * ------------------------------------------------------------
 * ・「使い方」ボタン（#phone-tutorialBtn）を押すと、クローゼットの上に説明の画面を重ねて出す
 * ・説明の画面のクローゼットは「絵」だけ（本物のボタンではない）。押しても画像選択・保存などは一切動かない
 * ・①〜⑤の説明ボタンを押すと、ルナの吹き出しの文章だけが変わる（クローゼットとルナの絵は動かさない）
 * ・閉じる（×・Escキー）と、元のクローゼット画面にそのまま戻る（クローゼットの状態には触れない）
 * ・画像の場所は「使い方」ボタンの data-static（/static/）から作る
 */
(function () {
  "use strict";

  const btn = document.getElementById("phone-tutorialBtn");
  if (!btn) return;
  const S = btn.dataset.static || "/static/";

  const INTRO = "クローゼットの使い方を説明するよ♪ 下の①〜⑤のボタンを押してね！";
  const STEPS = [
    { no: "①", label: "季節", text: "春・夏・秋・冬・コスプレの5つのジャンルに分けて、服の収納場所を切り替えられるよ♪" },
    { no: "②", label: "ハンガー", text: "各ハンガーに1着ずつ服を収納できるよ♪ ハンガーを押すと、収納されている服が中央に表示されるよ。" },
    { no: "③", label: "服を選択", text: "スマホに保存してある画像の中から、収納したい服の画像を選んでね♪ 選んだ画像はクローゼットの中央に表示されるよ。" },
    { no: "④", label: "SAVE", text: "中央に表示されている服を、選択したハンガーに保存するよ♪" },
    { no: "⑤", label: "GO", text: "収納した服は、私がルナの案内所で預かっておくね♪ 合成するときに使えるよ。" }
  ];
  const SEASON_ICONS = [
    ["sakura", "rgba(247, 197, 239, 0.85)"], ["himawari", "rgba(238, 222, 118, 0.85)"],
    ["momiji", "rgba(248, 191, 49, 0.85)"], ["snow", "rgba(240, 240, 246, 0.95)"],
    ["cos", "rgba(235, 160, 160, 0.6)"]
  ];

  let overlay = null;
  let bubble = null;
  let stepButtons = [];

  function el(tag, cls, attrs) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => {
      if (k === "text") e.textContent = attrs[k];
      else if (k === "style") e.setAttribute("style", attrs[k]);
      else e.setAttribute(k, attrs[k]);
    });
    return e;
  }

  // 位置は「クローゼットの画像（closet-open.png：1024×1536）の上のpx」で書き、絵の大きさに対する割合（%）にして置く。
  // 絵として使うのは、画像の透明な余白を除いた範囲（横 40〜985・縦 130〜）と、その下のボタン3つの段（〜1550）。
  // スマホの大きさが変わっても、枠と絵がずれない。
  const X0 = 40, Y0 = 130, FW = 945, FH = 1420;
  function place(e, x, y, w, h) {
    e.style.left = ((x - X0) / FW * 100) + "%";
    e.style.top = ((y - Y0) / FH * 100) + "%";
    if (w !== undefined) e.style.width = (w / FW * 100) + "%";
    if (h !== undefined) e.style.height = (h / FH * 100) + "%";
    return e;
  }

  function buildFigure() {
    const fig = el("div", "ct-figure", { "aria-hidden": "true" });
    // クローゼットの奥と、クローゼット本体（既存の画像。実際の画面と同じ重ね方）
    fig.appendChild(place(el("img", "ct-inside", { src: S + "images/backgrounds/closet-bg.png", alt: "" }), 223, 196, 633, 1085));
    fig.appendChild(place(el("img", "ct-closet", { src: S + "images/furnitures/closet-open.png", alt: "" }), 0, 0, 1024, 1536));
    // 季節ボタン（右の扉）。絵だけで、押しても何も起きない
    SEASON_ICONS.forEach(([name, bg], i) => {
      const b = place(el("div", "ct-season", { style: "background:" + bg }), 801, 222 + i * 145.5, 121, 121);
      b.appendChild(el("img", null, { src: S + "images/season-icons/" + name + ".png", alt: "" }));
      fig.appendChild(b);
    });
    // ハンガー（左の扉）
    for (let i = 0; i < 5; i++) {
      const h = place(el("div", "ct-hanger"), 74, 227 + i * 190, 150, 164);
      h.appendChild(el("img", null, { src: S + "images/furnitures/hanger.png", alt: "" }));
      fig.appendChild(h);
    }
    // 下のボタン（絵だけ。押しても画像選択・保存・移動は起きない）
    fig.appendChild(place(el("div", "ct-pill ct-pill-select", { text: "服を選択" }), 82, 1392, 270, 116));
    fig.appendChild(place(el("div", "ct-pill ct-pill-save", { text: "SAVE" }), 377, 1392, 270, 116));
    fig.appendChild(place(el("div", "ct-pill ct-pill-go", { text: "GO" }), 672, 1392, 245, 116));
    // 番号つきの枠：① 季節ボタン5つ ② ハンガー5つ ③ 服を選択 ④ SAVE ⑤ GO
    const frames = [
      [1, 787, 208, 149, 731],
      [2, 60, 213, 178, 952],
      [3, 68, 1376, 298, 148],
      [4, 363, 1376, 298, 148],
      [5, 658, 1376, 273, 148]
    ];
    frames.forEach(([n, x, y, w, h]) => {
      fig.appendChild(place(el("div", "ct-frame ct-c" + n), x, y, w, h));
      fig.appendChild(place(el("div", "ct-badge ct-c" + n, { text: String(n) }), x + 12, y));
    });
    return fig;
  }

  function build() {
    overlay = el("div", "ct-overlay", { role: "dialog", "aria-modal": "true", "aria-labelledby": "ct-title", hidden: "" });

    const head = el("div", "ct-head");
    head.appendChild(el("h2", "ct-title", { id: "ct-title", text: "クローゼットの使い方" }));
    const close = el("button", "ct-close", { type: "button", "aria-label": "使い方を閉じる", text: "×" });
    close.addEventListener("click", hide);
    head.appendChild(close);
    overlay.appendChild(head);

    const guide = el("div", "ct-guide");
    guide.appendChild(el("img", "ct-luna", { src: S + "images/calot.png", alt: "ルナ" }));
    bubble = el("p", "ct-bubble", { "aria-live": "polite" });
    guide.appendChild(bubble);
    overlay.appendChild(guide);

    const stage = el("div", "ct-stage");
    stage.appendChild(buildFigure());
    overlay.appendChild(stage);

    const steps = el("div", "ct-steps", { role: "group", "aria-label": "説明を選ぶ" });
    stepButtons = STEPS.map((s, i) => {
      const b = el("button", "ct-step ct-c" + (i + 1), { type: "button", "aria-pressed": "false" });
      b.appendChild(el("b", null, { text: s.no }));
      b.appendChild(el("span", null, { text: s.label }));
      b.addEventListener("click", () => select(i));
      steps.appendChild(b);
      return b;
    });
    overlay.appendChild(steps);

    overlay.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
    document.body.appendChild(overlay);
  }

  // 説明ボタン：吹き出しの文章だけを変える
  function select(i) {
    bubble.textContent = "";
    const line = el("span", "ct-bubble-text");     // 番号と文章を1つにまとめて、続けて折り返す
    if (i === null) {
      line.textContent = INTRO;
    } else {
      const s = STEPS[i];
      line.appendChild(el("span", "ct-bubble-num", { text: s.no }));
      line.appendChild(document.createTextNode(s.text));
    }
    bubble.appendChild(line);
    stepButtons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
  }

  function show() {
    if (!overlay) build();
    select(null);
    overlay.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    overlay.querySelector(".ct-close").focus();
  }

  function hide() {
    if (!overlay) return;
    overlay.hidden = true;
    btn.setAttribute("aria-expanded", "false");
    btn.focus();
  }

  btn.setAttribute("aria-expanded", "false");
  btn.addEventListener("click", show);
})();
