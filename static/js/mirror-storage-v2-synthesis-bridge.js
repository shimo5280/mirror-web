/* ============================================================
   mirror-storage-v2-synthesis-bridge.js
   ------------------------------------------------------------
   新ミラーストレージ仕様書 STEP 2
   「新ストレージ → 合成アプリ」の出口となる共通処理。

   ・ノーマル合成・シンプル合成など、今後複数の合成画面が増えても、
     同じこの関数を呼ぶだけで新ストレージ(window.MirrorStorageV2)から
     対象の画像（person または outfit）を1枚、画像IDで正確に取り出せる
     ようにするための共通層。
   ・実際の合成処理・Canvas操作には一切関与しない。画像を取得して
     返すところまでで責任を終える（読み込んだ画像をCanvasへ描画する
     処理は、今回は実装しない）。
   ・このファイルはまだどの合成画面（synthesis.html / simple-synthesis.html）
     にも読み込まれていない。実際に読み込んで使うのは今後のSTEPで行う。

   公開API： window.MirrorSynthesisBridge
     - fetchImage(imageId, expectedType?)
         画像IDを指定して、新ストレージから対象の画像を1枚取得する。
         「最新画像」等のあいまいな指定は行わず、必ず画像IDで特定する。
         expectedType（"person" または "outfit"）を渡すと、取得した
         画像の種類がそれと一致するかどうかも確認する。
         他ユーザーの画像は（既存の所有者チェックにより）取得できない。
     - PARAM_ID / PARAM_TYPE
         将来、ストレージ側の選択画面から合成画面へ遷移する際に
         URLへ付ける想定のパラメータ名（"storageV2ImageId" /
         "storageV2Type"）。今回はこの名前を決めるだけで、実際に
         URLを組み立てたり画面遷移したりする処理はまだ実装しない。
     - parseHandoffParams(searchParams?)
         上記パラメータをURLSearchParamsから読み取るだけのヘルパー。
         呼び出し側（将来の合成画面）が使う想定。
   ============================================================ */

(function (root) {
  "use strict";

  const PARAM_ID = "storageV2ImageId";
  const PARAM_TYPE = "storageV2Type";

  async function fetchImage(imageId, expectedType) {
    if (
      !root.MirrorStorageV2 ||
      typeof root.MirrorStorageV2.getForSynthesis !== "function"
    ) {
      throw new Error(
        "MirrorStorageV2 が見つかりません。mirror-storage-v2.js の読み込みを確認してください。"
      );
    }

    return root.MirrorStorageV2.getForSynthesis(imageId, expectedType);
  }

  function parseHandoffParams(searchParams) {
    const params =
      searchParams ||
      new URLSearchParams(root.location ? root.location.search : "");

    const imageId = params.get(PARAM_ID);
    const type = params.get(PARAM_TYPE);

    if (!imageId) return null;

    return { imageId, type: type || null };
  }

  root.MirrorSynthesisBridge = {
    PARAM_ID,
    PARAM_TYPE,
    fetchImage,
    parseHandoffParams
  };
})(typeof window !== "undefined" ? window : globalThis);
