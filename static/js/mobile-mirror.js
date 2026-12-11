const pageTop = document.getElementById("pageTop");
const pageRoomLeft = document.getElementById("pageRoomLeft");
const pageRoomRight = document.getElementById("pageRoomRight");



/* =========================
   中央ボタン
========================= */

const centerLeftBtn = document.getElementById("mobile-centerLeftBtn");
const centerRightBtn = document.getElementById("mobile-centerRightBtn");

/* =========================
   部屋ボタン
========================= */

const roomLeftBtn = document.getElementById("mobile-roomLeftBtn");
const roomRightBtn = document.getElementById("mobile-roomRightBtn");

/* =========================
   画面切替
========================= */

function showMobilePage(pageName) {

  pageTop.classList.add("hidden");
  pageRoomLeft.classList.add("hidden");
  pageRoomRight.classList.add("hidden");

  if (pageName === "center") {
    pageTop.classList.remove("hidden");
  }

  if (pageName === "left") {
    pageRoomLeft.classList.remove("hidden");
  }

  if (pageName === "right") {
    pageRoomRight.classList.remove("hidden");
  }
}

/* 初期表示 */
showMobilePage("center");

/* =========================
   中央 → 左部屋
========================= */

if (centerLeftBtn) {

  centerLeftBtn.addEventListener("click", () => {

    showMobilePage("left");

  });

}

/* =========================
   中央 → 右部屋
========================= */

if (centerRightBtn) {

  centerRightBtn.addEventListener("click", () => {

    showMobilePage("right");

  });

}

/* =========================
   左部屋 → 中央
========================= */

if (roomRightBtn) {

  roomRightBtn.addEventListener("click", () => {

    showMobilePage("center");

  });

}

/* =========================
   右部屋 → 中央
========================= */

if (roomLeftBtn) {

  roomLeftBtn.addEventListener("click", () => {

    showMobilePage("center");

  });

}
/* =========================
   時計
========================= */

function updateWallClock() {

  const now = new Date();

  const sec = now.getSeconds();
  const min = now.getMinutes();
  const hour = now.getHours();

  const secDeg = sec * 6;
  const minDeg = min * 6 + sec * 0.1;
  const hourDeg = (hour % 12) * 30 + min * 0.5;

  document.getElementById("mobile-secondHand")
    .style.transform = `rotate(${secDeg}deg)`;

  document.getElementById("mobile-minuteHand")
    .style.transform = `rotate(${minDeg}deg)`;

  document.getElementById("mobile-hourHand")
    .style.transform = `rotate(${hourDeg}deg)`;
}

updateWallClock();

setInterval(updateWallClock, 1000);

/* =========================
   アルバム
========================= */
document.addEventListener("DOMContentLoaded", () => {
  const mobileAlbumArea = document.getElementById("mobile-memorialArea");
  const mobileAlbumBtn = document.getElementById("mobile-albumBtn");

  if (!mobileAlbumArea || !mobileAlbumBtn) return;

  mobileAlbumArea.classList.remove("open");

  mobileAlbumBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    mobileAlbumArea.classList.toggle("open");
  });
});

/* =========================
   スマホ移動
========================= */

const mobilePhoneBtn = document.getElementById("mobile-phoneBtn");

if (mobilePhoneBtn) mobilePhoneBtn.addEventListener("click", () => {
  window.location.href = "/smartphone";
});

/* =========================
   クローゼット開
========================= */
const mobileClosetArea = document.getElementById("mobile-closetArea");
const mobileClosetOpenBtn = document.getElementById("mobile-closetOpenBtn");
const mobileClosetCloseBtn = document.getElementById("mobile-closetCloseBtn");


/* =========================
   クローゼット開
========================= */
if (mobileClosetOpenBtn && mobileClosetArea) mobileClosetOpenBtn.addEventListener("click", () => {
  mobileClosetArea.style.display = "block";
  mobileClosetOpenBtn.style.display = "none";

});

/* =========================
   クローゼット閉
========================= */
if (mobileClosetCloseBtn && mobileClosetArea) mobileClosetCloseBtn.addEventListener("click", () => {
  mobileClosetArea.style.display = "none";
  mobileClosetOpenBtn.style.display = "block";

});

// 季節ボタン

document.addEventListener("DOMContentLoaded", () => {
  const mobileSeasonButtons = document.querySelectorAll("#mobile-choiceRow button");
  mobileSeasonButtons.forEach((button) => {
    button.addEventListener("click", () => {
      mobileSeasonButtons.forEach((btn) => btn.classList.remove("active"));
      button.classList.add("active");

      console.log("選択中:", button.id);
    });
  });

  const mobileSpringBtn = document.getElementById("mobile-springBtn");
  if (mobileSpringBtn) mobileSpringBtn.classList.add("active");
});

const mobilestorageBtn = document.getElementById("mobile-storageBtn");

if (mobilestorageBtn) mobilestorageBtn.addEventListener("click", () => {
  window.location.href = "/smartphone-closet";
});