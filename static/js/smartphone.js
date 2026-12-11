const smartPhoneBody = document.getElementById("smartPhoneBody");
const smartPhoneScreen = document.getElementById("smartPhoneScreen");

let isPhoneOn = false;

/* ---------------------------------------------------------
   疑似スマホを「一度起こしたか」を覚えておく（このタブを開いている間だけ／sessionStorage）
   ・最初の起動：今までどおり、スリープ（画面OFF・ロック時計）から。タップで起動する
   ・そのあと、各機能から HOME で戻ってきたとき：スリープを経由せず、アイコンのホーム画面から始める
   ・オープニングの「はい」で入り直したとき、タブを新しく開いたときは、また最初の起動に戻る
     （オープニング側の script.js が、この目印を消す）
   ・覚えられない環境では、これまでどおり毎回スリープから始まる
   --------------------------------------------------------- */
const PHONE_AWAKE_KEY = "mirrorPhoneAwake";

function rememberPhoneAwake() {
  try { window.sessionStorage.setItem(PHONE_AWAKE_KEY, "1"); } catch (e) { /* 覚えられなくても動く */ }
}

function wasPhoneAwake() {
  try { return window.sessionStorage.getItem(PHONE_AWAKE_KEY) === "1"; } catch (e) { return false; }
}

// ふわっと切り替わる演出を一瞬だけ止めて、最初からホーム画面の状態にする
function showHomeImmediately() {
  const parts = smartPhoneScreen.querySelectorAll(".screenOff, #lockClock, #miniClock, .mainIconArea, .systemIconArea");
  parts.forEach((el) => { el.style.transition = "none"; });
  smartPhoneScreen.classList.add("on");
  isPhoneOn = true;
  void smartPhoneScreen.offsetWidth; // ここで一度、ホーム画面の状態を確定させる
  requestAnimationFrame(() => {
    parts.forEach((el) => { el.style.transition = ""; }); // 演出の設定は元に戻す
  });
}

if (!smartPhoneBody || !smartPhoneScreen) {
  // このIDの要素が無いと、本来このページはそもそも成立しない。
  // ただし、ここで止めてしまうと下のアイコン描画処理まで巻き込んで
  // 全滅するため、エラーは出しつつ処理は続行できるようにしておく。
  console.error(
    "smartphone.js: #smartPhoneBody または #smartPhoneScreen が見つかりません。" +
    "smartphone.html の構造が読み込まれているページで実行しているか確認してください。"
  );
} else {
  // HOME で戻ってきたとき（一度起こしてある）は、スリープを経由しない
  if (wasPhoneAwake()) showHomeImmediately();

  smartPhoneBody.addEventListener("click", () => {
    if (!isPhoneOn) {
      smartPhoneScreen.classList.add("on");
      isPhoneOn = true;
      rememberPhoneAwake();
    }
  });
}

function updateClock() {
  const now = new Date();

  const hour = String(now.getHours()).padStart(2, "0");
  const minute = String(now.getMinutes()).padStart(2, "0");

  const days = ["日", "月", "火", "水", "木", "金", "土"];

  const month = now.getMonth() + 1;
  const date = now.getDate();
  const day = days[now.getDay()];

  const clockTimeEl = document.getElementById("clockTime");
  const clockDateEl = document.getElementById("clockDate");
  const digitalTimeEl = document.getElementById("digitalTime");
  if (clockTimeEl) clockTimeEl.textContent = `${hour}:${minute}`;
  if (clockDateEl) clockDateEl.textContent = `${month}月${date}日 (${day})`;
  if (digitalTimeEl) digitalTimeEl.textContent = `${hour}:${minute}`;
}

updateClock();
setInterval(updateClock, 1000);

/* ============================================================
   ここから下：疑似スマホ「本体ハブ」としてのアプリ登録処理
   ------------------------------------------------------------
   各アプリの名前・アイコン・起動先URLは、このファイルではなく
   smartphone.html 内の window.MIRROR_APPS で定義する。
   新しいアプリを追加/削除/変更したいときは、この smartphone.js は
   触らず、MIRROR_APPS の配列だけを編集すればよい。
   ============================================================ */

// スマホ幅（CSSの @media (max-width: 768px) と同じ基準）かどうか
function isMobileViewport() {
  return window.innerWidth <= 768;
}

// 既存の命名（例: "cameraArea" の img は "cameraIcon"）を踏襲するための変換
function iconIdFromAppId(appId) {
  return appId.replace(/Area$/, "") + "Icon";
}

// 1アプリ分のボタンDOMを組み立てる（見た目は元のHTMLと同じ構造にする）
function createAppButton(app) {
  const button = document.createElement("button");
  button.type = "button";
  button.id = app.id;
  button.dataset.appId = app.id;

  if (app.icon) {
    const img = document.createElement("img");
    img.id = iconIdFromAppId(app.id);
    img.src = app.icon;
    img.alt = app.alt || app.name;
    button.appendChild(img);
  }

  const title = document.createElement("p");
  title.className = "title";
  title.textContent = app.name;
  button.appendChild(title);

  return button;
}

// 現在ホームに表示中の全アプリ（静的なMIRROR_APPS + 動的な登録分）。
// クリック処理はここから探すので、renderApps() のたびに更新する。
let currentApps = [];

// ストレージの管理画面で「ホーム画面に表示する」を付けたアプリを取得する。
// mirror-shared.js が読み込まれていない/失敗した場合は空配列を返すだけで、
// 既存のMIRROR_APPS表示には一切影響しない。
async function fetchDynamicHomeApps() {
  if (!window.MirrorAppRegistry || typeof window.MirrorAppRegistry.list !== "function") {
    return [];
  }
  try {
    const apps = await window.MirrorAppRegistry.list({ enabledOnly: true });
    return apps
      .filter((a) => a.showOnHome)
      .map((a) => ({
        id: a.appId,
        name: a.appName,
        icon: a.appIcon || null,
        alt: a.appName,
        area: a.homeArea === "system" ? "system" : "main",
        order: a.homeOrder || 0,
        enabled: true,
        desktopUrl: a.appUrl || null,
        mobileUrl: null
      }));
  } catch (e) {
    console.error("動的アプリの取得に失敗しました:", e);
    return [];
  }
}

// MIRROR_APPS（静的）とストレージ管理画面からの動的登録分を読み、
// 有効なアプリだけを表示順に並べてホーム画面へ描画する
async function renderApps() {
  const mainArea = document.querySelector(".mainIconArea");
  const systemArea = document.querySelector(".systemIconArea");
  if (!mainArea || !systemArea) return;

  const staticApps = Array.isArray(window.MIRROR_APPS) ? window.MIRROR_APPS : [];
  const dynamicApps = await fetchDynamicHomeApps();

  // idが重複した場合は静的な設定（コード側）を優先する
  const staticIds = new Set(staticApps.map((a) => a.id));
  const merged = staticApps.concat(dynamicApps.filter((a) => !staticIds.has(a.id)));
  currentApps = merged;

  const byArea = { main: [], system: [] };
  merged.forEach((app) => {
    if (!app || !app.enabled) return;
    if (app.area === "main") byArea.main.push(app);
    else if (app.area === "system") byArea.system.push(app);
  });

  byArea.main.sort((a, b) => (a.order || 0) - (b.order || 0));
  byArea.system.sort((a, b) => (a.order || 0) - (b.order || 0));

  mainArea.innerHTML = "";
  byArea.main.forEach((app) => mainArea.appendChild(createAppButton(app)));

  systemArea.innerHTML = "";
  byArea.system.forEach((app) => systemArea.appendChild(createAppButton(app)));
}

// 「ただいま開発中です」のお知らせ（疑似スマホの画面の中に、少しの間だけ出す）
let comingSoonTimer = null;
function showComingSoon() {
  if (!smartPhoneScreen) return;
  let box = document.getElementById("comingSoonToast");
  if (!box) {
    box = document.createElement("div");
    box.id = "comingSoonToast";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    box.textContent = "ただいま開発中です";
    box.style.cssText =
      "position:absolute;left:50%;top:44%;transform:translateX(-50%);" +
      "z-index:50;padding:10px 20px;border-radius:999px;" +
      "background:rgba(40,28,40,0.88);color:#fff;font-size:14px;" +
      "white-space:nowrap;pointer-events:none;transition:opacity .25s;opacity:0;";
    smartPhoneScreen.appendChild(box);
  }
  void box.offsetWidth;
  box.style.opacity = "1";
  if (comingSoonTimer) clearTimeout(comingSoonTimer);
  comingSoonTimer = setTimeout(() => { box.style.opacity = "0"; }, 1800);
}

// アプリの起動先を決めて遷移する。起動先が未設定のアプリは何もしない
// （＝これまでの「未接続のダミーボタン」と同じ挙動を維持する）
function launchApp(app) {
  // 既存の「ログイン」アイコンは、ログイン中だけ mode:"logout" になる
  // （smartphone.html側でJinjaにより切り替えている）。
  // その場合だけ、通常の遷移ではなく確認のうえログアウトフォームを送信する。
  if (app.id === "loginArea" && app.mode === "logout") {
    if (!window.confirm("ログアウトしますか？")) return;
    const logoutForm = document.getElementById("authLogoutForm");
    if (logoutForm) logoutForm.submit();
    return;
  }

  // 「開発中」のアプリ（comingSoon: true）は、遷移せずにお知らせだけ出す
  if (app.comingSoon) {
    showComingSoon();
    return;
  }

  const target = (isMobileViewport() && app.mobileUrl) ? app.mobileUrl : app.desktopUrl;
  if (!target) return;
  window.location.href = target;
}

// mainIconArea / systemIconArea 内のボタンクリックを一括で受け取る
function handleAppAreaClick(e) {
  const button = e.target.closest("button[data-app-id]");
  if (!button) return;
  e.stopPropagation();

  const app = currentApps.find((a) => a.id === button.dataset.appId);
  if (app) launchApp(app);
}

const mainIconArea = document.querySelector(".mainIconArea");
const systemIconArea = document.querySelector(".systemIconArea");
if (mainIconArea) mainIconArea.addEventListener("click", handleAppAreaClick);
if (systemIconArea) systemIconArea.addEventListener("click", handleAppAreaClick);

renderApps();