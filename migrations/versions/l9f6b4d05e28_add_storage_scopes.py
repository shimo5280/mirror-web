"""add storage_scopes (保存領域ID)

共通基盤 第2段階：端末内ストレージの保存データを、環境（データベース）ごとに分けるための表。
1行だけ（id=1）で、ランダムな保存領域IDを持つ。既存のテーブル・行には触れない。

Revision ID: l9f6b4d05e28
Revises: k8e5a3c94d17
Create Date: 2026-12-06 12:00:00.000000

"""
import secrets
from datetime import datetime

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'l9f6b4d05e28'
down_revision = 'k8e5a3c94d17'
branch_labels = None
depends_on = None


def upgrade():
    table = op.create_table('storage_scopes',
    sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('scope_id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('scope_id')
    )
    # このデータベースの保存領域IDを1つ作る（データベースごとに別の番号になる）
    op.bulk_insert(table, [{"id": 1, "scope_id": secrets.token_hex(16), "created_at": datetime.utcnow()}])


def downgrade():
    op.drop_table('storage_scopes')
