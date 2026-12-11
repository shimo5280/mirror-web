/* =========================================================
   ミラールームのクローゼット：新ストレージ(V2)の服を5枠に映す
   ---------------------------------------------------------
   ・スマホのクローゼット（/smartphone-closet）で入れた服を、
     ミラールームのクローゼットの5枠に、季節ごとに表示する（読み取り専用）
   ・枠を押すと、その服を中央のオーバーレイ（選択中の服の表示）に映す
   ・「Select」で、中央に映している服を合成（/synthesis）へ渡す（最大2枚）。
     1枚目のあとは「もう1枚追加しますか？」（YES / NO）を、HTML の #selectDisplay で聞く
     （その部品が無い画面では、聞かずに1枚で進む）
   ・合成へ移る前に、宇宙空間へ吸い込まれる短い演出を出す（このファイルの中だけで完結。CSSは使わない）
     渡すのは V2 の画像IDだけで、画像本体は渡さない
   ・記録は window.MirrorStorageV2.closet.get() から読むだけで、
     書き込み・削除・並べ替えはしない
   ・PC版（/mirror）とスマホ幅版（/mobile-mirror）の両方で使う。
     見つかった方の部品だけを動かす
   ・ログインしていない等で読み込めないときは、ハンガーの絵のまま何もしない
   ========================================================= */
(function () {
  "use strict";

  const SEASONS = ["spring", "summer", "autumn", "winter", "cosplay"];

  // PC版は接頭辞なし、スマホ幅版は "mobile-"。枠の画像のクラス名だけ版ごとに違う
  const ROOMS = [
    { prefix: "", imgClass: "slotClothImg" },
    { prefix: "mobile-", imgClass: "mobile-clothImg" }
  ];

  function setupRoom(room) {
    const container = document.getElementById(room.prefix + "CLOTHES");
    if (!container) return;

    const slots = Array.from(container.querySelectorAll("." + room.prefix + "clothSlot"));
    const selectedCloth = document.getElementById(room.prefix + "selectedCloth");
    const selectBtn = document.getElementById(room.prefix + "closetSelectBtn");
    // 「もう1枚追加しますか？」の部品（無い画面では null）
    const askBox = document.getElementById(room.prefix + "selectDisplay");
    const askYesBtn = document.getElementById(room.prefix + "selectYesBtn");
    const askNoBtn = document.getElementById(room.prefix + "selectNoBtn");
    // 1枚目として確定した服のID（「もう1枚追加しますか？」で「はい」のときだけ持つ）
    const state = { season: "spring", closet: null, slot: null, firstId: null, asking: false, leaving: false };

    // 枠をボタンとして使えるようにする（見た目と大きさは元のまま変えない）
    slots.forEach((slot, index) => {
      slot.setAttribute("role", "button");
      slot.setAttribute("tabindex", "0");
      slot.addEventListener("click", () => select(index));
      slot.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          select(index);
        }
      });
    });

    function currentImages() {
      return state.closet ? state.closet[state.season] : [null, null, null, null, null];
    }

    // 空の枠を押したときは何もしない。服が入った枠を押すと、中央に映す
    function select(index) {
      if (state.asking) return; // 質問に答えるまで、服は切り替えない
      if (!currentImages()[index]) return;
      state.slot = index;
      render();
    }

    // Select ボタンは、中央に服が映っている間だけ出す（それ以外は display:none）
    function setSelectVisible(visible) {
      if (selectBtn) selectBtn.style.display = visible && !state.asking ? "" : "none";
    }

    // 「もう1枚追加しますか？」の表示／非表示（表示中は Select は隠す）
    function setAsking(asking) {
      state.asking = asking;
      if (askBox) {
        askBox.style.display = asking ? "" : "none";
        if (asking) askBox.style.pointerEvents = "auto";
      }
      setSelectVisible(state.slot !== null);
    }
    setAsking(false); // 最初は出さない

    function showInOverlay(image) {
      const has = Boolean(image && image.dataUrl);
      if (selectedCloth) {
        if (has) {
          selectedCloth.src = image.dataUrl;
          selectedCloth.style.opacity = "1";
        } else {
          selectedCloth.removeAttribute("src");
          selectedCloth.style.opacity = "0";
        }
      }
      setSelectVisible(has);
    }

    setSelectVisible(false); // 最初は出さない

    function render() {
      const images = currentImages();
      if (state.slot !== null && !images[state.slot]) state.slot = null;
      slots.forEach((slot, index) => {
        const image = images[index];
        const hanger = slot.querySelector("." + room.prefix + "hangerIcon");
        let img = slot.querySelector("." + room.imgClass);
        if (image && image.dataUrl) {
          if (!img) {
            img = document.createElement("img");
            img.className = room.imgClass;
            img.alt = "";
            slot.appendChild(img);
          }
          img.src = image.dataUrl;
          if (hanger) hanger.style.display = "none";
        } else {
          if (img) img.remove();
          if (hanger) hanger.style.display = "";
        }
        slot.classList.toggle("filled", Boolean(image));
        slot.classList.toggle("empty", !image);
        slot.classList.toggle("selected", state.slot === index);
        slot.style.boxShadow = state.slot === index ? "0 0 0 3px rgba(255, 255, 255, 0.9)" : "";
        slot.setAttribute("aria-label", image ? "服を中央に映す" : "空き");
      });
      showInOverlay(state.slot !== null ? images[state.slot] : null);
    }

    async function reload() {
      try {
        state.closet = await window.MirrorStorageV2.closet.get();
      } catch (error) {
        console.warn("[room-closet] クローゼットを読み込めませんでした", error);
        state.closet = null;
      }
      render();
    }

    SEASONS.forEach((season) => {
      const button = document.getElementById(room.prefix + season + "Btn");
      if (!button) return;
      button.addEventListener("click", () => {
        if (state.asking) return;
        state.season = season;
        state.slot = null; // 季節を変えたら、中央の表示は空に戻す
        render();
      });
    });

    // 合成（ノーマル合成）へ、選んだ服のIDだけを持って移動する
    function navigateToSynthesis(ids) {
      let url = "/synthesis?outfit1Id=" + encodeURIComponent(ids[0]);
      if (ids[1]) url += "&outfit2Id=" + encodeURIComponent(ids[1]);
      window.location.href = url;
    }

    // 宇宙空間へ吸い込まれる演出（約1.8秒）。終わったら onDone を呼ぶ。
    // 画面全体に重ねた canvas に、星が渦を巻いて中心へ吸い込まれる様子を描く。
    function playSpaceTransition(onDone) {
      const reduce =
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const canvas = document.createElement("canvas");
      canvas.setAttribute("data-space-transition", "1");
      canvas.style.cssText =
        "position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:2147483000;" +
        "pointer-events:auto;background:#000;opacity:0;";
      const ctx = canvas.getContext && canvas.getContext("2d");
      if (!ctx || reduce) {
        // 描けない環境・動きを減らす設定：短く暗転するだけ
        canvas.style.transition = "opacity .3s ease";
        document.body.appendChild(canvas);
        requestAnimationFrame(() => (canvas.style.opacity = "1"));
        setTimeout(onDone, 350);
        return;
      }
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const W = (canvas.width = Math.floor(window.innerWidth * dpr));
      const H = (canvas.height = Math.floor(window.innerHeight * dpr));
      document.body.appendChild(canvas);
      const cx = W / 2;
      const cy = H / 2;
      const maxR = Math.hypot(cx, cy);
      const DURATION = 1800;
      const stars = [];
      for (let i = 0; i < 180; i++) {
        stars.push({
          a: Math.random() * Math.PI * 2,
          r: maxR * (0.15 + Math.random() * 0.95),
          v: 0.6 + Math.random() * 0.8,
          w: (0.6 + Math.random() * 1.6) * dpr,
          hue: 200 + Math.random() * 120,
        });
      }
      const start = performance.now();
      function frame(now) {
        const t = Math.min((now - start) / DURATION, 1);
        const ease = t * t; // だんだん速く吸い込まれる
        canvas.style.opacity = String(Math.min(t * 4, 1)); // 最初に素早く暗くなる
        ctx.fillStyle = "rgba(2, 0, 12, 0.35)"; // 少し残して尾を引かせる
        ctx.fillRect(0, 0, W, H);
        for (const st of stars) {
          const prevR = st.r;
          const prevA = st.a;
          st.r = Math.max(st.r - (maxR * 0.02 + maxR * 0.07 * ease) * st.v, 0);
          st.a += 0.02 + 0.08 * ease; // 渦を巻く
          if (st.r <= 2 * dpr && t < 0.85) {
            st.r = maxR * (0.6 + Math.random() * 0.5); // 吸い込まれたら外から補充
            st.a = Math.random() * Math.PI * 2;
            continue;
          }
          ctx.strokeStyle = "hsla(" + st.hue + ",90%,85%," + (0.4 + 0.6 * (1 - st.r / maxR)) + ")";
          ctx.lineWidth = st.w;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(prevA) * prevR, cy + Math.sin(prevA) * prevR);
          ctx.lineTo(cx + Math.cos(st.a) * st.r, cy + Math.sin(st.a) * st.r);
          ctx.stroke();
        }
        // 中心の光
        const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, maxR * (0.1 + 0.5 * ease));
        g.addColorStop(0, "rgba(255,255,255," + (0.15 + 0.85 * ease) + ")");
        g.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, W, H);
        if (t < 1) {
          requestAnimationFrame(frame);
        } else {
          onDone();
        }
      }
      requestAnimationFrame(frame);
    }

    // 合成へ：演出を見せてから、選んだ服のIDだけを持って移動する
    function goToSynthesis(ids) {
      if (state.leaving) return;
      state.leaving = true;
      setAsking(false);
      if (selectBtn) selectBtn.style.display = "none";
      playSpaceTransition(() => navigateToSynthesis(ids));
    }

    function onSelect() {
      if (state.leaving) return;
      const image = state.slot !== null ? currentImages()[state.slot] : null;
      if (!image || !image.id) {
        alert("服を選んでください");
        return;
      }

      // 2枚目：1枚目＋2枚目で合成へ（2枚目のあとは、追加の確認はしない）
      if (state.firstId) {
        if (image.id === state.firstId) {
          alert("同じ服です。別の服を選んでください");
          return;
        }
        goToSynthesis([state.firstId, image.id]);
        return;
      }

      // 1枚目：確定して、もう1枚追加するか聞く
      state.firstId = image.id;
      if (askBox && askYesBtn && askNoBtn) {
        setAsking(true); // YES / NO の押下で続きを処理する
        return;
      }
      // YES / NO の部品が無い画面：聞かずに、この1枚で合成へ
      console.warn("room-closet-v2.js: 確認パネルが見つからないため、1枚で合成へ進みます。");
      goToSynthesis([state.firstId]);
    }

    if (selectBtn) selectBtn.addEventListener("click", onSelect);
    // YES：ここに残って、別の服を選べる
    if (askYesBtn) askYesBtn.addEventListener("click", () => setAsking(false));
    // NO：この1枚で合成へ
    if (askNoBtn) {
      askNoBtn.addEventListener("click", () => {
        if (state.firstId) goToSynthesis([state.firstId]);
      });
    }

    // 別の画面（スマホのクローゼット）から戻ってきたときも最新にする
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) {
        // 合成から「戻る」で戻ってきた：演出を消して、選び直せる状態に戻す
        document.querySelectorAll("canvas[data-space-transition]").forEach((c) => c.remove());
        state.leaving = false;
        state.firstId = null;
        state.slot = null;
        setAsking(false);
        reload();
      }
    });

    reload();
  }

  if (!window.MirrorStorageV2 || !window.MirrorStorageV2.closet) {
    console.warn("[room-closet] MirrorStorageV2 が見つかりません。mirror-storage-v2.js の読み込みを確認してください。");
    return;
  }
  ROOMS.forEach(setupRoom);
})();

/* =========================
   DressUp：合成で作った完成画像を、鏡の中に映す
   ・合成から渡されるのは V2 の composite 画像のIDだけ（sessionStorage）
   ・IDで V2 から取り出し、鏡の画像（PC: #mirrorInner / スマホ: #mobile-mirrorInner）の src に入れる
   ・映すと同時に、通常の鏡（#mirrorWrap）を隠して DressUp用の鏡（#mirrorVisionWrap）を出す（スマホは mobile- 付き）。
     そのあと "mirror-dressup" を発火する
   ・CLOSEで DressUp用の鏡を閉じ、通常の鏡に戻して、完成画像を約3秒だけ重ねて見せてからフェードアウトする
========================= */
(function () {
  "use strict";

  const DRESSUP_KEY = "mirrorRoomDressUpCompositeId";

  // 投影先。スマホ版の要素名が変わったときは、ここの候補だけ直せばよい
  function findMirrorInner() {
    return document.getElementById("mirrorInner") || document.getElementById("mobile-mirrorInner");
  }

  // ---- 鏡の切り替え --------------------------------------------------
  // 通常の鏡: #mirrorWrap（中に #mirror-bg）／ DressUp用の鏡: #mirrorVisionWrap
  // スマホ幅版は、どちらも "mobile-" が付いた同じ構成。
  function mirrorParts(target) {
    const prefix = target.id.indexOf("mobile-") === 0 ? "mobile-" : "";
    const byId = (name) => document.getElementById(prefix + name);
    return {
      normal: byId("mirrorWrap"),
      normalBg: byId("mirror-bg"),
      vision: byId("mirrorVisionWrap"),
      closeBtn: byId("mirrorCloseBtn")
    };
  }

  let dress = null; // いまのDressUpの状態（通常の鏡の元の display、残像の要素・タイマー）

  // 残像を片づける（タイマーも止める）
  function clearAfterimage() {
    if (!dress) return;
    clearTimeout(dress.holdTimer);
    clearTimeout(dress.endTimer);
    if (dress.afterimage && dress.afterimage.parentNode) dress.afterimage.parentNode.removeChild(dress.afterimage);
    dress.afterimage = null;
  }

  // DressUp開始：通常の鏡を隠して、DressUp用の鏡を出す（二重表示にしない）
  function showMirror(target, dataUrl) {
    const parts = mirrorParts(target);
    if (!parts.vision) return;

    if (dress) {
      // 残像の途中でもう一度DressUpしたとき：残像は消して、通常の鏡の元の状態は引き継ぐ
      clearAfterimage();
    } else {
      dress = { normalDisplay: parts.normal ? parts.normal.style.display : "", afterimage: null };
    }
    if (parts.normal) parts.normal.style.display = "none";
    parts.vision.style.display = "block";
    dress.dataUrl = dataUrl;
    bindClose(target);
  }

  // CLOSE：DressUp用の鏡を閉じて、通常の鏡に戻る。
  // 戻った通常の鏡の上に、直前の完成画像を約3秒だけ重ねて見せ、最後にフェードアウトして消す。
  // （画像はDressUp時にV2から取り出した同じものを使う。新しく保存はしない）
  // 秒数はここの2つだけ直せばよい（合計およそ3秒）。
  const AFTERIMAGE_HOLD_MS = 2200; // そのまま見せる時間
  const AFTERIMAGE_FADE_MS = 800;  // フェードアウトの時間

  function bindClose(target) {
    const parts = mirrorParts(target);
    const btn = parts.closeBtn;
    if (!btn || btn.dataset.dressupBound === "1") return;
    btn.dataset.dressupBound = "1";

    btn.addEventListener("click", () => {
      const p = mirrorParts(target);
      if (!dress || !p.vision) return;

      // ① DressUp用の大きな表示を閉じる
      p.vision.style.display = "none";
      // ② 通常の鏡を元の状態に戻す
      if (p.normal) p.normal.style.display = dress.normalDisplay;

      // ③ 同じ完成画像を、通常の鏡の上に一時的に重ねる（通常の鏡の大きさに合わせる）
      clearAfterimage();
      if (p.normal && dress.dataUrl) {
        const bgW = (p.normalBg && p.normalBg.offsetWidth) || 280;
        const bgH = (p.normalBg && p.normalBg.offsetHeight) || bgW;
        const holder = document.createElement("div");
        holder.setAttribute("data-dressup-afterimage", "1");
        holder.style.cssText =
          "position:absolute;left:" + Math.round(bgW * 0.06) + "px;top:" + Math.round(bgH * 0.06) + "px;" +
          "width:" + Math.round(bgW * 0.88) + "px;height:" + Math.round(bgH * 0.88) + "px;" +
          "border-radius:50%;overflow:hidden;display:flex;align-items:center;justify-content:center;" +
          "z-index:20;pointer-events:none;opacity:1;transition:none;";
        const img = document.createElement("img");
        img.alt = "";
        img.src = dress.dataUrl;
        // 縦横比は崩さない（contain）
        img.style.cssText = "width:72%;height:88%;object-fit:contain;display:block;";
        holder.appendChild(img);
        p.normal.appendChild(holder);
        dress.afterimage = holder;

        // ④ 約3秒そのまま見せて、⑤ フェードアウトして消す
        dress.holdTimer = setTimeout(() => {
          holder.style.transition = "opacity " + AFTERIMAGE_FADE_MS + "ms ease";
          holder.style.opacity = "0";
        }, AFTERIMAGE_HOLD_MS);
        dress.endTimer = setTimeout(finish, AFTERIMAGE_HOLD_MS + AFTERIMAGE_FADE_MS);
      } else {
        finish();
      }

      // ⑥ 終わり：一時画像を確実に消して、通常のミラールームの状態へ完全に戻す
      function finish() {
        clearAfterimage();
        target.removeAttribute("src"); // 次のDressUpまで、前の画像を残さない
        dress = null;
        document.dispatchEvent(new CustomEvent("mirror-dressup-closed"));
      }
    });
  }

  async function showDressUpImage() {
    let id = null;
    try {
      id = sessionStorage.getItem(DRESSUP_KEY);
      if (id) sessionStorage.removeItem(DRESSUP_KEY); // 1回だけ使う（再読み込みで出し直さない）
    } catch (e) {
      return;
    }
    if (!id) return;

    const target = findMirrorInner();
    if (!target) return;
    if (!window.MirrorStorageV2 || typeof window.MirrorStorageV2.get !== "function") {
      console.warn("[dressup] MirrorStorageV2 が見つかりません。");
      return;
    }

    try {
      const item = await window.MirrorStorageV2.get(id);
      // 自分の「完成画像（composite）」だけを映す。人物・服が来ても映さない
      if (!item || item.type !== "composite" || !item.dataUrl) {
        console.warn("[dressup] 完成画像として取り出せませんでした:", id);
        return;
      }
      target.src = item.dataUrl;
      showMirror(target, item.dataUrl);
      document.dispatchEvent(new CustomEvent("mirror-dressup", { detail: { id: item.id } }));
    } catch (e) {
      console.error("[dressup] 完成画像の取り出しに失敗しました:", e);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", showDressUpImage);
  } else {
    showDressUpImage();
  }
})();

/* =========================
   放置リセット：最後に触ってから30分たったら、ミラールームを開き直して「まっさらな鏡」に戻す
   ・合成と同じ共通部品（synthesis-work-state.js の SynthesisWorkState）を使う。
     最後に触った時刻の記録と、30分の判定は、その部品が持つ
   ・戻るのは「作業の途中」だけ：選んでいる服、「もう1枚追加しますか？」の途中、ドレスアップの表示、季節のタブ
     （開き直すので、季節は春に戻る）。V2に保存した人物・服・完成画像、ログイン状態には触れない
   ・画面を開いたまま放置／スマホがスリープ／ほかの画面から戻る、のどれでも、時刻の差で判定する
   ・アルバムを開いたまま放置した場合も、開き直しで閉じる（アルバムの画像は消えない）
   ・部品が読み込まれていない画面では、何もしない（ミラールームはこれまでどおり動く）
   ・PC版（/mirror）とスマホ幅版（/mobile-mirror）の両方で働く
========================= */
(function () {
  "use strict";

  if (!window.SynthesisWorkState) {
    console.warn("[room-idle] SynthesisWorkState が見つかりません。synthesis-work-state.js の読み込みを確認してください。");
    return;
  }

  const WORK_KEY = "mirrorRoomWork"; // 「ミラールームを開いている」目印（30分の判定に使う）
  try {
    sessionStorage.setItem(WORK_KEY, "1");
  } catch (e) {
    return; // 一時保存が使えないときは、何もしない（開き直しを繰り返さないため）
  }

  const work = window.SynthesisWorkState.create({
    name: "room",
    // 期限が来たら、これらの目印を消してから開き直す（合成から渡された目印・演出の目印の取り残しも消える）
    keys: [WORK_KEY, "mirrorRoomDressUpCompositeId", "mirrorDressUpFx"]
  });
  work.startWatch();
})();
