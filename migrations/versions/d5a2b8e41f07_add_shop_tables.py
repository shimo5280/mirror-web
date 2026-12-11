"""add shop tables (shop_categories, shop_items)

ショップの商品管理用に、テーブルを2つ「新しく作る」だけのマイグレーション。
既存のテーブル（users / admin_users）や、その中のデータには一切触れない。
データ（初期カテゴリ・商品）も、この中では入れない。

Revision ID: d5a2b8e41f07
Revises: c3f1a7d92b10
Create Date: 2026-10-11 05:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd5a2b8e41f07'
down_revision = 'c3f1a7d92b10'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('shop_categories',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=40), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('shop_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('category_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('description', sa.String(length=80), nullable=True),
    sa.Column('price', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('image_url', sa.String(length=500), nullable=False),
    sa.Column('image_public_id', sa.String(length=300), nullable=False),
    sa.Column('is_published', sa.Boolean(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.CheckConstraint('price >= 0', name='ck_shop_items_price_nonneg'),
    sa.ForeignKeyConstraint(['category_id'], ['shop_categories.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('shop_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_shop_items_category_id'), ['category_id'], unique=False)


def downgrade():
    # ショップ用に作った2つのテーブルだけを消す（他のテーブルには触れない）
    with op.batch_alter_table('shop_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_shop_items_category_id'))

    op.drop_table('shop_items')
    op.drop_table('shop_categories')
