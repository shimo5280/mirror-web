/*
 * shop-data.js
 * ------------------------------------------------------------
 * 無料ショップ「LUMIÈRE by ミラー」の看板・背景の設定と、デザイン確認用の仮データ。
 *
 * ・第2段階から、実際の商品と売り場は、管理者が登録した内容（DB）を、
 *   /api/shop/items から取得して表示する。このファイルの floors（下の仮データ）は使わない。
 * ・使うのは、shopName / shopSub / tagline / backgroundImage（看板と背景）だけ。
 * ・floors の仮データ（6売り場×3着）は、アドレスの最後に ?sample=1 を付けたときの、
 *   デザイン確認用。サーバーのデータとは無関係。
 * ・データの形（サーバーのAPIも、同じ形で返す）
 *
 * データの形
 *   shopName / shopSub / tagline : 看板の表示
 *   backgroundImages             : 店内の背景写真（left / front / right の3枚）。商品の位置に合わせて入れ替わる
 *   backgroundImage              : 背景写真が1枚のときのURL。空なら、CSSで描いた背景を使う
 *   floors[]                     : 売り場（系統）。表示順
 *     id                         : 売り場のID（将来、管理者が名前を変えても変わらない値）
 *     name                       : 売り場の名前（仮設定。管理者が後から変更できる想定）
 *     items[]                    : その売り場の商品（表示順。今は3着）
 *       id                       : 商品ID（将来、画像・配布・合成アプリへの送信で使う）
 *       name / spec              : 商品名 / サイズや色などの説明
 *       kind                     : "normal"（普通の服） | "cosplay"（コスプレ風の服）
 *       image                    : 商品画像のURL（空なら、ハンガーのプレースホルダー）
 *
 * 構成：6売り場 × 3着 = 18着（各売り場：普通の服2着 + コスプレ風1着）
 */
window.MIRROR_SHOP_DATA = {
  shopName: "LUMIÈRE",
  shopSub: "by ミラー",
  tagline: "新作リアルコレクション展示中",
  // 店内の背景写真（左・正面・右の3枚）。商品を切り替えると、位置に合わせて入れ替わる
  //   最初の商品 → 左、真ん中 → 正面、最後の商品 → 右（商品が2つなら 左と右）
  //   3枚そろっていないとき、または空のときは、backgroundImage の1枚（それも空なら CSS の背景）を使う
  backgroundImages: {
    left: "/static/images/shop-bg-left.jpg",
    front: "/static/images/shop-bg-front.jpg",
    right: "/static/images/shop-bg-right.jpg"
  },
  backgroundImage: "/static/images/shop-bg-front.jpg",

  floors: [
    {
      id: "floor-1",
      name: "デイリーフェミニン",
      items: [
        { id: "f1-i1", name: "カシュクール シアーブラウス", spec: "フリーサイズ • ペールローズ / アイボリー", kind: "normal", image: "" },
        { id: "f1-i2", name: "フレア ロングスカート", spec: "フリーサイズ • ミルクベージュ", kind: "normal", image: "" },
        { id: "f1-i3", name: "クラシック メイド風ワンピース", spec: "フリーサイズ • ブラック / ホワイト", kind: "cosplay", image: "" }
      ]
    },
    {
      id: "floor-2",
      name: "オケージョン",
      items: [
        { id: "f2-i1", name: "ドレープ ロングワンピース", spec: "フリーサイズ • シャンパンゴールド", kind: "normal", image: "" },
        { id: "f2-i2", name: "パールボタン カーディガン", spec: "フリーサイズ • アイボリー", kind: "normal", image: "" },
        { id: "f2-i3", name: "魔法少女風 フリルドレス", spec: "フリーサイズ • ピンク / ホワイト", kind: "cosplay", image: "" }
      ]
    },
    {
      id: "floor-3",
      name: "カジュアル",
      items: [
        { id: "f3-i1", name: "オーバーサイズ コットンTシャツ", spec: "フリーサイズ • ホワイト", kind: "normal", image: "" },
        { id: "f3-i2", name: "ワイドストレート デニム", spec: "フリーサイズ • ライトブルー", kind: "normal", image: "" },
        { id: "f3-i3", name: "うさ耳フード パーカー", spec: "フリーサイズ • ライラック", kind: "cosplay", image: "" }
      ]
    },
    {
      id: "floor-4",
      name: "ナチュラル",
      items: [
        { id: "f4-i1", name: "リネン ブレンドシャツ", spec: "フリーサイズ • オートミール", kind: "normal", image: "" },
        { id: "f4-i2", name: "ティアード ロングスカート", spec: "フリーサイズ • モスグリーン", kind: "normal", image: "" },
        { id: "f4-i3", name: "森の妖精風 ワンピース", spec: "フリーサイズ • セージグリーン", kind: "cosplay", image: "" }
      ]
    },
    {
      id: "floor-5",
      name: "ストリート",
      items: [
        { id: "f5-i1", name: "ロゴ ビッグスウェット", spec: "フリーサイズ • ヘザーグレー", kind: "normal", image: "" },
        { id: "f5-i2", name: "カーゴ ワイドパンツ", spec: "フリーサイズ • カーキ", kind: "normal", image: "" },
        { id: "f5-i3", name: "近未来サイバー ジャケット", spec: "フリーサイズ • シルバー / ブラック", kind: "cosplay", image: "" }
      ]
    },
    {
      id: "floor-6",
      name: "モード",
      items: [
        { id: "f6-i1", name: "テーラード ロングジャケット", spec: "フリーサイズ • チャコール", kind: "normal", image: "" },
        { id: "f6-i2", name: "センタープレス ストレートパンツ", spec: "フリーサイズ • ブラック", kind: "normal", image: "" },
        { id: "f6-i3", name: "ヴァンパイア風 ロングケープ", spec: "フリーサイズ • ワインレッド / ブラック", kind: "cosplay", image: "" }
      ]
    }
  ]
};
