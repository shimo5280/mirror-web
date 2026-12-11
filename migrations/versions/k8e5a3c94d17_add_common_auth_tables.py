"""add common auth tables (api_tokens, retired_member_ids)

共通基盤 第1段階のための「追加だけ」のマイグレーション。
  ・api_tokens          アプリ版（Android・iOS）のログイン用の合言葉（ハッシュだけを保存）
  ・retired_member_ids  完全削除された会員の会員ID（別の会員に二度と使わないための記録）
既存のテーブル（users など）と、その行（会員情報など）には触れない。

Revision ID: k8e5a3c94d17
Revises: j7d4f0b82c35
Create Date: 2026-12-06 11:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'k8e5a3c94d17'
down_revision = 'j7d4f0b82c35'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('api_tokens',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('device_name', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('last_used_at', sa.DateTime(), nullable=True),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_api_tokens_user_id', 'api_tokens', ['user_id'], unique=False)

    op.create_table('retired_member_ids',
    sa.Column('user_id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('retired_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('user_id')
    )


def downgrade():
    # 今回足した2つの表だけを消す（既存のテーブル・会員情報には触れない）
    op.drop_table('retired_member_ids')
    op.drop_index('ix_api_tokens_user_id', table_name='api_tokens')
    op.drop_table('api_tokens')
