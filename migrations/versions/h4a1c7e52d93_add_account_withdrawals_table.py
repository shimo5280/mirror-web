"""add account_withdrawals table

退会の手続き中（30日の猶予）の記録用に、テーブルを1つ「新しく作る」だけのマイグレーション。
既存のテーブル（users など）や、その中のデータには一切触れない。

Revision ID: h4a1c7e52d93
Revises: g2d9e3b60a47
Create Date: 2026-10-15 13:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'h4a1c7e52d93'
down_revision = 'g2d9e3b60a47'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('account_withdrawals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('withdrawn_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id')
    )


def downgrade():
    # 退会の記録用に作った1つのテーブルだけを消す（他のテーブルには触れない）
    op.drop_table('account_withdrawals')
