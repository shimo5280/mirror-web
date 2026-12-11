"""add ops capacity/load monitoring (運営管理②：ops_metrics, ops_check_state, ops_settings の列)

運営管理②（容量・負荷監視）のための「追加だけ」のマイグレーション。
  ・新しい表 ops_metrics（点検ごとの数値）・ops_check_state（点検の状態と「点検中」の印）
  ・ops_settings に、容量の上限と、容量・負荷の警告基準の列を追加（既存の行は初期値になる）
既存のテーブルの行（会員情報など）には触れない。

Revision ID: n2b9d6f27a40
Revises: m1a7c5e16f39
Create Date: 2026-12-06 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'n2b9d6f27a40'
down_revision = 'm1a7c5e16f39'
branch_labels = None
depends_on = None

NEW_INT_COLUMNS = [
    ("usage_warn_pct", "80"), ("usage_crit_pct", "95"),
    ("mem_warn_pct", "85"), ("mem_crit_pct", "95"),
    ("cpu_warn_pct", "85"), ("cpu_crit_pct", "95"),
    ("resp_warn_ms", "2000"), ("resp_crit_ms", "5000"),
    ("spike_factor", "5"), ("spike_min_requests", "300"),
]


def upgrade():
    op.create_table('ops_metrics',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('measured_at', sa.DateTime(), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('value', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ops_metrics_measured_at', 'ops_metrics', ['measured_at'], unique=False)
    op.create_index('ix_ops_metrics_key', 'ops_metrics', ['key'], unique=False)

    op.create_table('ops_check_state',
    sa.Column('name', sa.String(length=30), nullable=False),
    sa.Column('last_started_at', sa.DateTime(), nullable=True),
    sa.Column('last_finished_at', sa.DateTime(), nullable=True),
    sa.Column('last_ok_at', sa.DateTime(), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('summary', sa.String(length=300), nullable=True),
    sa.Column('consecutive_failures', sa.Integer(), nullable=False),
    sa.Column('lock_until', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('name')
    )

    with op.batch_alter_table('ops_settings') as batch_op:
        batch_op.add_column(sa.Column('db_limit_mb', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('cloudinary_credit_limit', sa.Float(), nullable=True))
        for name, default in NEW_INT_COLUMNS:
            batch_op.add_column(sa.Column(name, sa.Integer(), nullable=False, server_default=default))


def downgrade():
    with op.batch_alter_table('ops_settings') as batch_op:
        for name, _ in reversed(NEW_INT_COLUMNS):
            batch_op.drop_column(name)
        batch_op.drop_column('cloudinary_credit_limit')
        batch_op.drop_column('db_limit_mb')
    op.drop_table('ops_check_state')
    op.drop_index('ix_ops_metrics_key', table_name='ops_metrics')
    op.drop_index('ix_ops_metrics_measured_at', table_name='ops_metrics')
    op.drop_table('ops_metrics')
