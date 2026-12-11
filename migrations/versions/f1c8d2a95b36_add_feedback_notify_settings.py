"""add feedback_notify_settings table

お問い合わせの通知設定用に、テーブルを1つ「新しく作る」だけのマイグレーション。
既存のテーブル（users / admin_users / shop_* / feedback_*）や、その中のデータには一切触れない。
設定の行は、ここでは入れない（管理画面で初めて保存したときに作られる）。

Revision ID: f1c8d2a95b36
Revises: e7b3c9a41d28
Create Date: 2026-10-13 09:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f1c8d2a95b36'
down_revision = 'e7b3c9a41d28'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('feedback_notify_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('notify_email', sa.String(length=255), nullable=True),
    sa.Column('notify_inquiry', sa.Boolean(), nullable=False),
    sa.Column('notify_survey_only', sa.Boolean(), nullable=False),
    sa.Column('last_error', sa.String(length=300), nullable=True),
    sa.Column('last_error_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    # 通知設定用に作った1つのテーブルだけを消す（他のテーブルには触れない）
    op.drop_table('feedback_notify_settings')
