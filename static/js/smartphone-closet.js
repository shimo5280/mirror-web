/* =========================================================
   スマホのクローゼット（/smartphone-closet）
   ---------------------------------------------------------
   ・季節ボタン（5つ）で季節を選ぶと、その季節の5枠をハンガーに表示する
   ・ハンガーを押すと、ログイン中の会員のストレージにある「服」の画像から選んで、その枠に入れる
   ・「服を選択」で端末の写真を選び、SAVE でストレージへ「服」として保存して、選んでいる枠に入れる
   ・GO で部屋（/mirror）に戻る
   画像本体は新ストレージ（window.MirrorStorageV2）に置いたまま、クローゼット
   （window.MirrorStorageV2.closet）には画像のIDだけを記録する。
   どちらもログイン中の会員のデータだけを扱う（mirror-storage-v2.js）。
   ・「削除」は枠から外すだけ。画像本体はストレージに残る（完全な削除はルナ案内所から行う）
   ・5枠がすべて埋まっているときは、上書きせずに削除をうながす
   ========================================================= */
(function () {
  "use strict";

  const SEASONS = [
    { key: "spring", buttonId: "phone-springBtn", label: "春" },
    { key: "summer", buttonId: "phone-summerBtn", label: "夏" },
    { key: "autumn", buttonId: "phone-autumnBtn", label: "秋" },
    { key: "winter", buttonId: "phone-winterBtn", label: "冬" },
    { key: "cosplay", buttonId: "phone-cosplayBtn", label: "コスプレ" }
  ];

  const state = {
    season: "spring",
    slot: null, // 選んでいる枠（0〜4）。未選択は null
    closet: null, // MirrorStorageV2.closet.get() の結果
    pending: null // 端末から選んだ、まだ保存していない写真 { dataUrl, name }
  };

  const slotButtons = Array.from(document.querySelectorAll(".phone-clothSlot"));
  const selectedCloth = document.getElementById("phone-selectedCloth");
  const fileInput = document.getElementById("phone-clothFileInput");
  const selectFileBtn = document.getElementById("phone-selectFileBtn");
  const saveBtn = document.getElementById("phone-saveClothBtn");
  const goBtn = document.getElementById("phone-goBtn");

  /* ---------- お知らせ ---------- */
  const status = document.createElement("p");
  status.id = "phone-closetStatus";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  document.body.appendChild(status);
  let statusTimer = null;

  function notify(message, isError) {
    clearTimeout(statusTimer);
    status.textContent = message || "";
    status.classList.toggle("error", Boolean(isError));
    if (message && !isError) statusTimer = setTimeout(() => { status.textContent = ""; }, 4000);
  }

  function seasonLabel(key) {
    const season = SEASONS.find((s) => s.key === key);
    return season ? season.label : key;
  }

  function slotName(slot) {
    return `${seasonLabel(state.season)}の枠${slot + 1}`;
  }

  function imageName(image) {
    return (image && (image.label || image.note)) || "服の画像";
  }

  /* ---------- 表示 ---------- */
  function currentImages() {
    return state.closet ? state.closet[state.season] : [null, null, null, null, null];
  }

  function render() {
    SEASONS.forEach((season) => {
      const button = document.getElementById(season.buttonId);
      if (!button) return;
      const active = season.key === state.season;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const images = currentImages();
    slotButtons.forEach((button, index) => {
      const image = images[index];
      const hanger = button.querySelector(".phone-hangerIcon");
      let clothImg = button.querySelector(".phone-slotClothImg");
      if (image) {
        if (!clothImg) {
          clothImg = document.createElement("img");
          clothImg.className = "phone-slotClothImg";
          button.appendChild(clothImg);
        }
        clothImg.src = image.dataUrl;
        clothImg.alt = "";
        if (hanger) hanger.style.display = "none";
      } else {
        if (clothImg) clothImg.remove();
        if (hanger) hanger.style.display = "";
      }
      button.classList.toggle("empty", !image);
      button.classList.toggle("filled", Boolean(image));
      button.classList.toggle("selected", state.slot === index);
      button.setAttribute("aria-label", `${slotName(index)}：${image ? imageName(image) : "空き"}`);
    });

    // 中央：保存前の写真 → 選んでいる枠の服 の順に表示する
    const shown = state.pending ? state.pending.dataUrl : state.slot !== null && images[state.slot] ? images[state.slot].dataUrl : "";
    if (shown) {
      selectedCloth.src = shown;
      selectedCloth.classList.add("show");
    } else {
      selectedCloth.removeAttribute("src");
      selectedCloth.classList.remove("show");
    }
    saveBtn.classList.toggle("ready", Boolean(state.pending));
  }

  async function reload() {
    try {
      state.closet = await window.MirrorStorageV2.closet.get();
    } catch (error) {
      console.error("[closet] クローゼットを読み込めませんでした", error);
      notify(error && error.message ? error.message : "クローゼットを読み込めませんでした。", true);
    }
    render();
  }

  /* ---------- 服を選ぶ画面 ---------- */
  const picker = document.createElement("div");
  picker.id = "phone-clothPicker";
  picker.setAttribute("role", "dialog");
  picker.setAttribute("aria-modal", "true");
  picker.innerHTML =
    '<div class="phone-pickerSheet">' +
    '<p class="phone-pickerTitle" id="phone-pickerTitle"></p>' +
    '<div class="phone-pickerGrid" id="phone-pickerGrid"></div>' +
    '<div class="phone-pickerActions">' +
    '<button type="button" class="phone-pickerClear" id="phone-pickerClear">削除</button>' +
    '<button type="button" id="phone-pickerClose">閉じる</button>' +
    "</div></div>";
  picker.setAttribute("aria-labelledby", "phone-pickerTitle");
  document.body.appendChild(picker);
  const pickerTitle = document.getElementById("phone-pickerTitle");
  const pickerGrid = document.getElementById("phone-pickerGrid");
  const pickerClear = document.getElementById("phone-pickerClear");
  const pickerClose = document.getElementById("phone-pickerClose");

  function closePicker() {
    picker.classList.remove("open");
  }

  async function openPicker(slot) {
    pickerTitle.textContent = `${slotName(slot)}に入れる服を選ぶ`;
    pickerGrid.textContent = "";
    const current = currentImages()[slot];
    pickerClear.style.display = current ? "" : "none";
    picker.classList.add("open");
    pickerClose.focus();

    let clothes = [];
    try {
      clothes = await window.MirrorStorageV2.list({ type: "outfit" });
    } catch (error) {
      console.error("[closet] ストレージを読み込めませんでした", error);
      const message = document.createElement("p");
      message.className = "phone-pickerEmpty";
      message.textContent = error && error.message ? error.message : "ストレージを読み込めませんでした。";
      pickerGrid.appendChild(message);
      return;
    }
    if (!clothes.length) {
      const message = document.createElement("p");
      message.className = "phone-pickerEmpty";
      message.textContent = "ストレージに服の画像がありません。閉じてから「服を選択」で写真を選び、SAVE で保存できます。";
      pickerGrid.appendChild(message);
      return;
    }
    clothes.forEach((image) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "phone-pickerItem" + (current && current.id === image.id ? " current" : "");
      item.setAttribute("aria-label", `${imageName(image)}を${slotName(slot)}に入れる`);
      const img = document.createElement("img");
      img.src = image.dataUrl;
      img.alt = "";
      const name = document.createElement("span");
      name.textContent = imageName(image);
      item.append(img, name);
      item.addEventListener("click", async () => {
        try {
          await window.MirrorStorageV2.closet.setSlot(state.season, slot, image.id);
          closePicker();
          await reload();
          notify(`${slotName(slot)}に入れました。`);
        } catch (error) {
          console.error("[closet] 枠に登録できませんでした", error);
          notify(error && error.message ? error.message : "枠に登録できませんでした。", true);
        }
      });
      pickerGrid.appendChild(item);
    });
  }

  pickerClear.addEventListener("click", async () => {
    if (state.slot === null) return;
    try {
      await window.MirrorStorageV2.closet.clearSlot(state.season, state.slot);
      closePicker();
      await reload();
      notify(`${slotName(state.slot)}から外しました（画像はストレージに残っています）。`);
    } catch (error) {
      console.error("[closet] 枠を空にできませんでした", error);
      notify(error && error.message ? error.message : "枠を空にできませんでした。", true);
    }
  });
  pickerClose.addEventListener("click", closePicker);
  picker.addEventListener("click", (event) => {
    if (event.target === picker) closePicker();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && picker.classList.contains("open")) closePicker();
  });

  /* ---------- 季節ボタン・ハンガー ---------- */
  SEASONS.forEach((season) => {
    const button = document.getElementById(season.buttonId);
    if (!button) return;
    button.type = "button";
    button.setAttribute("aria-label", season.label);
    button.title = season.label;
    button.addEventListener("click", () => {
      state.season = season.key;
      state.slot = null;
      render();
    });
  });

  slotButtons.forEach((button, index) => {
    button.addEventListener("click", () => {
      state.slot = index;
      render();
      openPicker(index);
    });
  });

  /* ---------- 服を選択・SAVE・GO ---------- */
  selectFileBtn.addEventListener("click", () => fileInput.click());

  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    fileInput.value = "";
    if (!file) return;
    if (!file.type || !file.type.startsWith("image/")) {
      notify("画像のファイルを選んでください。", true);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      state.pending = { dataUrl: String(reader.result), name: file.name.replace(/\.[^.]+$/, "") };
      render();
      notify("SAVE を押すと、ストレージに「服」として保存して、選んでいる枠に入れます。");
    };
    reader.onerror = () => notify("写真を読み込めませんでした。", true);
    reader.readAsDataURL(file);
  });

  saveBtn.addEventListener("click", async () => {
    if (!state.pending) {
      notify("先に「服を選択」で写真を選んでください。", true);
      return;
    }
    // 5枠がすべて埋まっているときは、上書きせずに削除をうながす
    const images = currentImages();
    if (images.every((image) => image)) {
      notify("5枠がすべて使われています。不要になったものは削除してください。", true);
      return;
    }
    // 入れる枠: 選んでいる枠が空ならそこ。そうでなければ、この季節の最初の空き枠
    const slot = state.slot !== null && !images[state.slot] ? state.slot : images.findIndex((image) => !image);
    saveBtn.disabled = true;
    try {
      const saved = await window.MirrorStorageV2.registerOutfit(state.pending.dataUrl, {
        label: state.pending.name
      });
      await window.MirrorStorageV2.closet.setSlot(state.season, slot, saved.id);
      state.pending = null;
      state.slot = slot;
      await reload();
      notify(`ストレージに保存して、${slotName(slot)}に入れました。`);
    } catch (error) {
      console.error("[closet] 保存できませんでした", error);
      notify(error && error.message ? error.message : "保存できませんでした。", true);
    } finally {
      saveBtn.disabled = false;
    }
  });

  goBtn.addEventListener("click", () => {
    window.location.href = "/mirror";
  });

  if (!window.MirrorStorageV2 || !window.MirrorStorageV2.closet) {
    notify("ストレージを読み込めませんでした。ページを開き直してください。", true);
    return;
  }
  render();
  reload();
})();