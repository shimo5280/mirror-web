/* ============================================================
   static/js/announcement-badge.js
   ------------------------------------------------------------
   疑似スマホの「お知らせ」アイコン（#announcementArea）に、未読の件数を
   赤い数字で表示する。
   ・smartphone.js はアイコンを動的に作るので、できあがったら（MutationObserver）つける。
   ・件数は /announcements/unread-count から取る。取れなくても、アイコンはそのまま使える。
   ・画面が見えるようになったとき（タブに戻ったとき）にも、件数を取り直す。
   既存のJS・CSSには触れない。
============================================================ */
(function () {
  "use strict";
  const BTN_ID = "announcementArea";
  const URL = "/announcements/unread-count";

  // 赤い数字の見た目（このファイルの中だけで完結させる）
  const style = document.createElement("style");
  style.textContent =
    "#" + BTN_ID + "{position:relative;}" +
    "#" + BTN_ID + " .announcementBadge{position:absolute;top:-5px;left:calc(50% + 10px);" +
    "min-width:18px;height:18px;padding:0 5px;box-sizing:border-box;border-radius:9px;" +
    "background:#e0334f;color:#fff;font-size:11px;font-weight:700;line-height:18px;" +
    "text-align:center;border:1.5px solid #fff;pointer-events:none;z-index:2;}" +
    "#" + BTN_ID + " .announcementBadge[hidden]{display:none;}";
  document.head.appendChild(style);

  let lastCount = 0;

  function paint() {
    const btn = document.getElementById(BTN_ID);
    if (!btn) return;
    let badge = btn.querySelector(".announcementBadge");
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "announcementBadge";
      badge.setAttribute("aria-label", "未読のお知らせ");
      btn.appendChild(badge);
    }
    badge.textContent = lastCount > 99 ? "99+" : String(lastCount);
    badge.hidden = lastCount <= 0;
  }

  function refresh() {
    fetch(URL, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || typeof data.count !== "number") return;
        lastCount = data.count;
        paint();
      })
      .catch(function () { /* 取れなければ、バッジを出さないだけ */ });
  }

  // アイコンができたら（描画のたびに）バッジをつけ直す
  const area = document.querySelector(".systemIconArea");
  if (area) {
    new MutationObserver(paint).observe(area, { childList: true });
  }
  paint();
  refresh();
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) refresh();
  });
})();
