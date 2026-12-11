"""
shop_models.py
------------------------------------------------------------
無料ショップ「LUMIÈRE by ミラー」の商品とカテゴリ（系統）のDBモデル。

・既存の models.py（User / AdminUser）は変更せず、ショップ用は、このファイルに分けている。
  db は、既存と同じ extensions.py のものを使う。
・テーブルは新規の2つだけ（shop_categories / shop_items）。既存のテーブルには触れない。
  作成は、migrations/versions/d5a2b8e41f07_add_shop_tables.py（flask db upgrade）で行う。
・商品画像は、Cloudinaryに保存し、そのURLと public_id だけをここに持つ。
"""

from datetime import datetime

from extensions import db

# 商品の種類（ショップ画面の右上のタグ）。第1段階のデザインの「普通の服 / コスプレ風」。
KIND_NORMAL = "normal"
KIND_COSPLAY = "cosplay"
KIND_LABELS = {KIND_NORMAL: "普通の服", KIND_COSPLAY: "コスプレ風"}


class ShopCategory(db.Model):
    """ショップの売り場（系統）。管理者が名前と並び順を設定する。"""

    __tablename__ = "shop_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), unique=True, nullable=False)
    # 小さい順に、ショップ画面に並ぶ
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    items = db.relationship("ShopItem", back_populates="category", lazy="dynamic")


class ShopItem(db.Model):
    """ショップの商品1着。"""

    __tablename__ = "shop_items"
    __table_args__ = (db.CheckConstraint("price >= 0", name="ck_shop_items_price_nonneg"),)

    id = db.Column(db.Integer, primary_key=True)

    # カテゴリを消そうとしたとき、商品が残っていたら消せない（商品を巻き込んで消さない）
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("shop_categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    category = db.relationship("ShopCategory", back_populates="items")

    name = db.Column(db.String(60), nullable=False)
    # 任意。ショップ画面では、商品名の下の1行（サイズや色など）に表示される
    description = db.Column(db.String(80), nullable=True)
    # 円。無料商品は 0
    price = db.Column(db.Integer, nullable=False, default=0)
    # "normal"（普通の服）| "cosplay"（コスプレ風）
    kind = db.Column(db.String(10), nullable=False, default=KIND_NORMAL)

    # Cloudinary上の画像
    image_url = db.Column(db.String(500), nullable=False)
    image_public_id = db.Column(db.String(300), nullable=False)

    # 公開された商品だけが、ショップ画面に出る
    is_published = db.Column(db.Boolean, nullable=False, default=False)
    # 同じカテゴリの中で、小さい順に並ぶ
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
