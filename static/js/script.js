
const mirrorBtn = document.getElementById("mirrorBtn");

/* =========================================================
   ご利用前の確認ダイアログ
   ---------------------------------------------------------
   ・「ミラーへ進む」ボタンを押すと、先にこの確認を出す。
   ・はい   → これまでと同じ移動先（/smartphone）へ進む。
             あわせて「確認済み」をこの端末のブラウザに覚えさせ、次からは確認を出さずに進む。
   ・いいえ → ダイアログを閉じて、オープニング画面にとどまる（覚えさせない。次も確認を出す）。
   ・覚えるのは端末のブラウザごと（ログイン前の画面なので、アカウントには覚えさせられない）。
     別の端末・別のブラウザ・ブラウザのデータを消したときは、もう一度だけ確認が出る。
   ・見た目はこのファイルの中だけで作る（index.html / style.css は変えない）。
     クラス名は「mcd-」で始め、既存の見た目とぶつからないようにしている。
   ========================================================= */
const ENTRY_URL = "/smartphone"; // 従来の移動先（変更しない）

function goToMirror() {
  // オープニングから入るときは、疑似スマホを毎回スリープからの起動にする
  // （疑似スマホ側の smartphone.js が覚えている「起こした」目印を消す）
  try { window.sessionStorage.removeItem("mirrorPhoneAwake"); } catch (e) { /* noop */ }
  window.location.href = ENTRY_URL;
}

// 「はい」を押したことを覚えておく目印（localStorage）。
// 保存できない環境（プライベートブラウズなど）では、これまでどおり毎回確認を出す。
const AGREED_KEY = "mirrorEntryNoticeAgreed";

function hasAgreed() {
  try {
    return window.localStorage.getItem(AGREED_KEY) === "1";
  } catch (e) {
    return false;
  }
}

function rememberAgreed() {
  try {
    window.localStorage.setItem(AGREED_KEY, "1");
  } catch (e) {
    /* 覚えられなくても、そのまま進む */
  }
}

const confirmDialog = (function () {
  let overlay = null;
  let lastFocus = null;

  const CSS = `
.mcd-overlay{
  position:fixed; inset:0; z-index:1000;
  display:none; align-items:center; justify-content:center;
  padding:16px; box-sizing:border-box;
  background:rgba(40,20,40,.35);
  -webkit-backdrop-filter:blur(3px); backdrop-filter:blur(3px);
}
.mcd-overlay.mcd-open{ display:flex; }
.mcd-box{
  width:min(360px,100%); box-sizing:border-box;
  padding:24px 20px 20px;
  border-radius:20px;
  border:2px solid rgba(255,255,255,.75);
  background:rgba(255,255,255,.92);
  box-shadow:0 16px 40px rgba(0,0,0,.18);
  color:#4a3a46; text-align:center;
  font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;
}
.mcd-title{
  margin:0 0 14px; font-size:17px; font-weight:800;
  letter-spacing:.06em; color:#e20b89;
}
.mcd-text{ margin:0 0 8px; font-size:14px; line-height:1.7; }
/* 文の区切りでだけ折り返す（「ん。」だけが次の行に落ちないように） */
.mcd-text span{ display:inline-block; }
.mcd-question{ margin:14px 0 0; font-size:15px; font-weight:700; }
.mcd-buttons{ display:flex; gap:12px; margin-top:20px; }
.mcd-buttons button{
  flex:1; min-height:48px; border-radius:24px;
  font-size:15px; font-weight:800; letter-spacing:.06em;
  cursor:pointer; font-family:inherit;
  -webkit-tap-highlight-color:transparent;
}
.mcd-no{ border:2px solid #e9a3c8; background:#fff; color:#b5537f; }
.mcd-yes{ border:2px solid #e20b89; background:#e20b89; color:#fff; }
.mcd-buttons button:focus-visible{ outline:3px solid #7cc8ff; outline-offset:2px; }
`;

  function build() {
    const style = document.createElement("style");
    style.textContent = CSS;
    document.head.appendChild(style);

    overlay = document.createElement("div");
    overlay.className = "mcd-overlay";
    overlay.innerHTML =
      '<div class="mcd-box" role="dialog" aria-modal="true" aria-labelledby="mcdTitle" aria-describedby="mcdBody">' +
        '<p class="mcd-title" id="mcdTitle">ご利用前の確認</p>' +
        '<div id="mcdBody">' +
          '<p class="mcd-text"><span>ミラーは女性向けに</span><span>設計されたアプリです。</span></p>' +
          '<p class="mcd-text"><span>現在、男性向けの服や機能には</span><span>対応しておりません。</span></p>' +
          '<p class="mcd-question">このまま進みますか？</p>' +
        '</div>' +
        '<div class="mcd-buttons">' +
          '<button type="button" class="mcd-no">いいえ</button>' +
          '<button type="button" class="mcd-yes">はい</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(overlay);

    overlay.querySelector(".mcd-no").addEventListener("click", close);
    overlay.querySelector(".mcd-yes").addEventListener("click", function () {
      rememberAgreed();
      close();
      goToMirror();
    });

    // Esc キーは「いいえ」と同じ。Tab で外へ出ないよう、2つのボタンの間で回す
    overlay.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
        return;
      }
      if (e.key === "Tab") {
        const btns = overlay.querySelectorAll("button");
        const first = btns[0];
        const last = btns[btns.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    });
  }

  function open() {
    if (!overlay) build();
    lastFocus = document.activeElement;
    overlay.classList.add("mcd-open");
    overlay.querySelector(".mcd-no").focus();
  }

  function close() {
    if (!overlay) return;
    overlay.classList.remove("mcd-open");
    if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
  }

  return { open: open, close: close };
})();

mirrorBtn.addEventListener("click", () => {
  // 一度「はい」を押した端末では、確認を出さずにそのまま進む
  if (hasAgreed()) {
    goToMirror();
    return;
  }
  confirmDialog.open();
});

// ブラウザの「戻る」でこの画面に戻ったとき、ダイアログが開いたままにならないようにする
window.addEventListener("pageshow", () => {
  confirmDialog.close();
});
