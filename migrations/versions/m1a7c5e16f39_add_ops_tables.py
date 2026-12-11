"""add ops tables (運営管理①：ops_events, ops_alerts, ops_mail_log, ops_settings)

運営管理①（守りの土台）のための「追加だけ」のマイグレーション。既存のテーブル・行には触れない。

Revision ID: m1a7c5e16f39
Revises: l9f6b4d05e28
Create Date: 2026-12-06 14:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'm1a7c5e16f39'
down_revision = 'l9f6b4d05e28'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ops_events',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('area', sa.String(length=80), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=False),
    sa.Column('error_type', sa.String(length=80), nullable=True),
    sa.Column('message', sa.String(length=300), nullable=True),
    sa.Column('alert_id', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ops_events_occurred_at', 'ops_events', ['occurred_at'], unique=False)
    op.create_index('ix_ops_events_kind', 'ops_events', ['kind'], unique=False)
    op.create_index('ix_ops_events_alert_id', 'ops_events', ['alert_id'], unique=False)

    op.create_table('ops_alerts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('fingerprint', sa.String(length=130), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('area', sa.String(length=80), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('first_at', sa.DateTime(), nullable=False),
    sa.Column('last_at', sa.DateTime(), nullable=False),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.Column('last_error_type', sa.String(length=80), nullable=True),
    sa.Column('last_message', sa.String(length=300), nullable=True),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.Column('last_mail_at', sa.DateTime(), nullable=True),
    sa.Column('mail_count', sa.Integer(), nullable=False),
    sa.Column('count_at_last_mail', sa.Integer(), nullable=False),
    sa.Column('recovery_mailed', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ops_alerts_fingerprint', 'ops_alerts', ['fingerprint'], unique=False)
    op.create_index('ix_ops_alerts_status', 'ops_alerts', ['status'], unique=False)

    op.create_table('ops_mail_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('sent_at', sa.DateTime(), nullable=False),
    sa.Column('alert_id', sa.Integer(), nullable=True),
    sa.Column('mail_kind', sa.String(length=20), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('detail', sa.String(length=300), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ops_mail_log_sent_at', 'ops_mail_log', ['sent_at'], unique=False)
    op.create_index('ix_ops_mail_log_alert_id', 'ops_mail_log', ['alert_id'], unique=False)

    op.create_table('ops_settings',
    sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('alert_email', sa.String(length=255), nullable=True),
    sa.Column('error_threshold', sa.Integer(), nullable=False),
    sa.Column('error_window_minutes', sa.Integer(), nullable=False),
    sa.Column('daily_mail_limit', sa.Integer(), nullable=False),
    sa.Column('critical_daily_mail_limit', sa.Integer(), nullable=False),
    sa.Column('resend_hours_warning', sa.Integer(), nullable=False),
    sa.Column('resend_hours_critical', sa.Integer(), nullable=False),
    sa.Column('resolve_minutes', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('ops_settings')
    op.drop_index('ix_ops_mail_log_alert_id', table_name='ops_mail_log')
    op.drop_index('ix_ops_mail_log_sent_at', table_name='ops_mail_log')
    op.drop_table('ops_mail_log')
    op.drop_index('ix_ops_alerts_status', table_name='ops_alerts')
    op.drop_index('ix_ops_alerts_fingerprint', table_name='ops_alerts')
    op.drop_table('ops_alerts')
    op.drop_index('ix_ops_events_alert_id', table_name='ops_events')
    op.drop_index('ix_ops_events_kind', table_name='ops_events')
    op.drop_index('ix_ops_events_occurred_at', table_name='ops_events')
    op.drop_table('ops_events')
