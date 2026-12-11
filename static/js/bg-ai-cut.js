/*
 * AIで切り抜く（透明化アプリ用）  static/js/bg-ai-cut.js
 * ------------------------------------------------------------
 * ・「AIで切り抜く」を押したときに初めて、AIを動かす部品（onnxruntime-web）を読み込む。
 *   押さなければ何も読み込まない（今までと同じ）
 * ・AIの本体（IS-Net general-use・uint8量子化・約44MB・Apache-2.0）は Hugging Face から読み込み、
 *   ブラウザのキャッシュに残す（2回目からは通信しない）
 * ・写真はサーバーに送らない。端末の中（CPU・WebAssembly）だけで処理する
 *   （IS-Net は GPU（WebGPU）では動かない処理を含むため、CPU だけを使う）
 *
 * 使い方： MirrorAICut.cut(canvas, onStatus) → Promise<Uint8Array>（canvas と同じ大きさの透明度 0〜255）
 */
(function(){
  "use strict";

  const ORT_VER = "1.31.1";
  const ORT_BASE = "https://cdn.jsdelivr.net/npm/onnxruntime-web@" + ORT_VER + "/dist/";
  const MODEL_URL = "https://huggingface.co/SacredNoir/isnet-general-use-onnx/resolve/main/isnet-general-use-q8.onnx";
  const SIZE = 1024;
  const CACHE_NAME = "mirror-ai-cut-v1";

  let ortPromise = null;     // 部品の読み込み（1回だけ）
  let sessionPromise = null; // AIの準備（1回だけ。失敗したら次に押したとき作り直す）

  function mb(n){ return (n / 1024 / 1024).toFixed(1) + "MB"; }

  function loadOrt(){
    if(window.ort) return Promise.resolve(window.ort);
    if(ortPromise) return ortPromise;
    ortPromise = new Promise((resolve, reject)=>{
      const s = document.createElement("script");
      s.src = ORT_BASE + "ort.all.min.js";
      s.async = true;
      s.onload = ()=> window.ort ? resolve(window.ort) : reject(new Error("AIを動かす部品を読み込めませんでした"));
      s.onerror = ()=>{ ortPromise = null; s.remove(); reject(new Error("AIを動かす部品を読み込めませんでした（通信の状態を確かめてください）")); };
      document.head.appendChild(s);
    });
    return ortPromise;
  }

  async function fetchModel(onStatus){
    let cache = null;
    try{ cache = await caches.open(CACHE_NAME); }catch(_){ cache = null; }
    if(cache){
      try{
        const hit = await cache.match(MODEL_URL);
        if(hit) return await hit.arrayBuffer();
      }catch(_){}
    }
    const res = await fetch(MODEL_URL, { mode: "cors" });
    if(!res.ok) throw new Error("AIの本体を読み込めませんでした（" + res.status + "）");
    const total = Number(res.headers.get("content-length")) || 0;
    let buf;
    if(res.body && res.body.getReader){
      const reader = res.body.getReader();
      const chunks = []; let got = 0;
      for(;;){
        const { done, value } = await reader.read();
        if(done) break;
        chunks.push(value); got += value.length;
        onStatus("AIを読み込み中（初回だけ）… " + mb(got) + (total ? " ／ " + mb(total) : ""));
      }
      const u8 = new Uint8Array(got); let off = 0;
      for(const c of chunks){ u8.set(c, off); off += c.length; }
      buf = u8.buffer;
    }else{
      onStatus("AIを読み込み中（初回だけ）…");
      buf = await res.arrayBuffer();
    }
    if(cache){
      try{ await cache.put(MODEL_URL, new Response(buf.slice(0), { headers: { "Content-Type": "application/octet-stream" } })); }
      catch(_){ /* 端末の空きが足りないなど：次回また読み込む */ }
    }
    return buf;
  }

  function getSession(onStatus){
    if(sessionPromise) return sessionPromise;
    sessionPromise = (async ()=>{
      onStatus("AIを準備しています…");
      const ort = await loadOrt();
      ort.env.wasm.wasmPaths = ORT_BASE;
      ort.env.wasm.numThreads = 1;
      const buf = await fetchModel(onStatus);
      onStatus("AIを準備しています…");
      return await ort.InferenceSession.create(new Uint8Array(buf), { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
    })();
    sessionPromise.catch(()=>{ sessionPromise = null; });
    return sessionPromise;
  }

  async function cut(srcCanvas, onStatus){
    onStatus = onStatus || function(){};
    const session = await getSession(onStatus);
    const ort = window.ort;
    onStatus("AIで切り抜いています…");
    await new Promise((r)=> setTimeout(r, 30));      // 文字を画面に出してから重い処理に入る

    // 1024×1024 に縮めて、AIに渡す形（rembg と同じ：x/255 − 0.5）にする
    const tmp = document.createElement("canvas");
    tmp.width = SIZE; tmp.height = SIZE;
    const tc = tmp.getContext("2d");
    tc.drawImage(srcCanvas, 0, 0, SIZE, SIZE);
    const d = tc.getImageData(0, 0, SIZE, SIZE).data;
    const n = SIZE * SIZE;
    const f = new Float32Array(3 * n);
    for(let i = 0; i < n; i++){
      const j = i * 4;
      f[i] = d[j] / 255 - 0.5; f[i + n] = d[j + 1] / 255 - 0.5; f[i + 2 * n] = d[j + 2] / 255 - 0.5;
    }
    const feeds = {}; feeds[session.inputNames[0]] = new ort.Tensor("float32", f, [1, 3, SIZE, SIZE]);
    let results;
    try{ results = await session.run(feeds); }
    catch(e){ sessionPromise = null; try{ await session.release(); }catch(_){} throw e; }
    const out = results[session.outputNames[0]].data;

    // 出力を 0〜1 に引き伸ばし、ほぼ透明・ほぼ不透明はそれぞれ 0・255 にそろえる（うっすら残る背景を消す）
    let mi = Infinity, ma = -Infinity;
    for(let i = 0; i < n; i++){ const v = out[i]; if(v < mi) mi = v; if(v > ma) ma = v; }
    const r = (ma - mi) || 1;
    const mimg = tc.createImageData(SIZE, SIZE);
    for(let i = 0; i < n; i++){
      let a = Math.round((out[i] - mi) / r * 255);
      if(a < 10) a = 0; else if(a > 245) a = 255;
      const j = i * 4;
      mimg.data[j] = mimg.data[j + 1] = mimg.data[j + 2] = 255; mimg.data[j + 3] = a;
    }
    tc.putImageData(mimg, 0, 0);

    // 元の大きさに戻す
    const W = srcCanvas.width, H = srcCanvas.height;
    const big = document.createElement("canvas");
    big.width = W; big.height = H;
    const bc = big.getContext("2d");
    bc.imageSmoothingEnabled = true;
    bc.drawImage(tmp, 0, 0, W, H);
    const bd = bc.getImageData(0, 0, W, H).data;
    const mask = new Uint8Array(W * H);
    for(let i = 0; i < mask.length; i++) mask[i] = bd[i * 4 + 3];
    tmp.width = tmp.height = 0; big.width = big.height = 0;
    return mask;
  }

  window.MirrorAICut = { cut };
})();
