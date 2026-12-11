/* ============================================================
   static/js/announcements.js
   ------------------------------------------------------------
   お知らせ画面（templates/announcements.html）の動き。
   ・お知らせの題名を押すと、本文を開く／もう一度押すと閉じる
   ・未読のお知らせを初めて開いたら、「読んだ」とサーバーに伝えて（/announcements/<番号>/read）、NEW の印を消す
     （伝えられなかったときは、NEW を残しておく。次に開いたときにもう一度伝える）
   ほかの画面のJSには触れない。
============================================================ */
(function () {
  "use strict";
  const root = document.getElementById("anRoot");
  if (!root) return;
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  // 例：/announcements/0/read → 0 の所を、そのお知らせの番号に置きかえて使う
  const urlTemplate = root.dataset.readUrlTemplate || "";

  function readUrl(id) {
    return urlTemplate.replace(/\/0\/read$/, "/" + encodeURIComponent(id) + "/read");
  }

  function markRead(item) {
    if (item.dataset.unread !== "1" || item.dataset.sending === "1" || !urlTemplate) return;
    item.dataset.sending = "1";
    fetch(readUrl(item.dataset.id), {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf }
    })
      .then(function (r) {
        if (!r.ok) throw new Error("status " + r.status);
        item.dataset.unread = "0";
        item.classList.remove("isUnread");
        const badge = item.querySelector(".anNew");
        if (badge) badge.hidden = true;
      })
      .catch(function () { /* NEW は残す。次に開いたときにもう一度伝える */ })
      .then(function () { item.dataset.sending = "0"; });
  }

  root.querySelectorAll(".anItem").forEach(function (item) {
    const head = item.querySelector(".anHead");
    const body = item.querySelector(".anBodyText");
    if (!head || !body) return;
    head.addEventListener("click", function () {
      const open = head.getAttribute("aria-expanded") === "true";
      head.setAttribute("aria-expanded", open ? "false" : "true");
      body.hidden = open;
      if (!open) markRead(item);
    });
  });
})();
