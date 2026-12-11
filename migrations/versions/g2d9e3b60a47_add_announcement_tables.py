"""add announcements and announcement_reads tables

お知らせ機能用に、テーブルを2つ「新しく作る」だけのマイグレーション。
既存のテーブル（users / admin_users / shop_* / feedback_*）や、その中のデータには一切触れない。

Revision ID: g2d9e3b60a47
Revises: f1c8d2a95b36
Create Date: 2026-10-14 22:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'g2d9e3b60a47'
down_revision = 'f1c8d2a95b36'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('announcements',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('is_published', sa.Boolean(), nullable=False),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('announcement_reads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('announcement_id', sa.Integer(), nullable=False),
    sa.Column('read_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['announcement_id'], ['announcements.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'announcement_id', name='uq_announcement_reads_user_announcement')
    )
    with op.batch_alter_table('announcement_reads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_announcement_reads_announcement_id'), ['announcement_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_announcement_reads_user_id'), ['user_id'], unique=False)


def downgrade():
    # お知らせ用に作った2つのテーブルだけを消す（他のテーブルには触れない）
    with op.batch_alter_table('announcement_reads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_announcement_reads_user_id'))
        batch_op.drop_index(batch_op.f('ix_announcement_reads_announcement_id'))
    op.drop_table('announcement_reads')
    op.drop_table('announcements')
