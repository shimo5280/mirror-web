"""add member usage stats (運営管理③：member_usage_days, ops_stats, ops_settings の週次報告の列)

運営管理③（会員数・利用状況）のための「追加だけ」のマイグレーション。
  ・新しい表 member_usage_days（会員が使った日の記録。13か月で削除）
  ・新しい表 ops_stats（個人を含まない日別・月別の集計値）
  ・ops_settings に、週次報告メールの「有効・無効／曜日／時刻」の列を追加（最初は無効・月曜・9時）
既存のテーブルの行（会員情報など）には触れない。

Revision ID: o3c8e7a38b51
Revises: n2b9d6f27a40
Create Date: 2026-12-06 17:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'o3c8e7a38b51'
down_revision = 'n2b9d6f27a40'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('member_usage_days',
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('client', sa.String(length=10), nullable=False),
    sa.Column('service', sa.String(length=20), nullable=False),
    sa.Column('first_at', sa.DateTime(), nullable=False),
    sa.Column('last_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('day', 'user_id', 'client', 'service')
    )
    op.create_index('ix_member_usage_days_user_id', 'member_usage_days', ['user_id'], unique=False)
    op.create_index('ix_member_usage_days_last_at', 'member_usage_days', ['last_at'], unique=False)

    op.create_table('ops_stats',
    sa.Column('period', sa.String(length=10), nullable=False),
    sa.Column('start', sa.Date(), nullable=False),
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('dim', sa.String(length=40), nullable=False),
    sa.Column('value', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('period', 'start', 'key', 'dim')
    )

    with op.batch_alter_table('ops_settings') as batch_op:
        batch_op.add_column(sa.Column('weekly_report_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('weekly_report_weekday', sa.Integer(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('weekly_report_hour', sa.Integer(), nullable=False, server_default='9'))


def downgrade():
    with op.batch_alter_table('ops_settings') as batch_op:
        batch_op.drop_column('weekly_report_hour')
        batch_op.drop_column('weekly_report_weekday')
        batch_op.drop_column('weekly_report_enabled')
    op.drop_table('ops_stats')
    op.drop_index('ix_member_usage_days_last_at', table_name='member_usage_days')
    op.drop_index('ix_member_usage_days_user_id', table_name='member_usage_days')
    op.drop_table('member_usage_days')
