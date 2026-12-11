const closetArea = document.getElementById("closetArea");
const closetSound = document.getElementById("closetSound");
const storageBtn = document.getElementById("storageBtn");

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

  document.getElementById("secondHand")
    .style.transform = `rotate(${secDeg}deg)`;

  document.getElementById("minuteHand")
    .style.transform = `rotate(${minDeg}deg)`;

  document.getElementById("hourHand")
    .style.transform = `rotate(${hourDeg}deg)`;
}

updateWallClock();

setInterval(updateWallClock, 1000);

/* =========================
   アルバム
========================= */
document.addEventListener("DOMContentLoaded", () => {
  const albumArea = document.getElementById("memorialArea");
  const albumBtn = document.getElementById("albumBtn");

  if (!albumArea || !albumBtn) return;

  albumArea.classList.remove("open");

  albumBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    albumArea.classList.toggle("open");
  });
});



/* =========================
   スマホ移動
========================= */

const phoneBtn = document.getElementById("phoneBtn");

if (phoneBtn) phoneBtn.addEventListener("click", () => {
  window.location.href = "/smartphone";
});
/* =========================
   クローゼット開
========================= */

const closetOpenBtn = document.getElementById("closetOpenBtn");
const closetCloseBtn = document.getElementById("closetCloseBtn");

if (closetOpenBtn && closetArea) closetOpenBtn.addEventListener("click", () => {
  closetArea.style.display = "block";
  closetOpenBtn.style.display = "none";

  if (closetSound) {
    closetSound.currentTime = 0;
    closetSound.play();
  }
 
});

if (closetCloseBtn && closetArea) closetCloseBtn.addEventListener("click", () => {
  closetArea.style.display = "none";
  closetOpenBtn.style.display = "block";

});


// 季節ボタン

document.addEventListener("DOMContentLoaded", () => {
  const seasonButtons = document.querySelectorAll("#choiceRow button");
  seasonButtons.forEach((button) => {
    button.addEventListener("click", () => {
      seasonButtons.forEach((btn) => btn.classList.remove("active"));
      button.classList.add("active");

      console.log("選択中:", button.id);
    });
  });

  const springBtn = document.getElementById("springBtn");
  if (springBtn) springBtn.classList.add("active");
});


if (storageBtn) storageBtn.addEventListener("click", () => {
  window.location.href = "/smartphone-closet";
});

/* =========================
   時間背景
========================= */

const timeBg = document.getElementById("timeBg");
const hour = new Date().getHours();

let bgImage = "test-noon.png";

if (hour >= 5 && hour < 10) {
  bgImage = "test-morning.png";
} else if (hour >= 10 && hour < 16) {
  bgImage = "test-noon.png";
} else if (hour >= 16 && hour < 19) {
  bgImage = "test-evening.png";
} else if (hour >= 19 && hour < 23) {
  bgImage = "test-night.png";
} else {
  bgImage = "test-midnight.png";
}

timeBg.style.backgroundImage =
  `url("/static/images/times/${bgImage}")`;
