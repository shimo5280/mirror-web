"""add feedback tables (feedback_submissions, feedback_answers)

アンケート付きお問い合わせフォーム用に、テーブルを2つ「新しく作る」だけのマイグレーション。
既存のテーブル（users / admin_users / shop_*）や、その中のデータには一切触れない。

Revision ID: e7b3c9a41d28
Revises: d5a2b8e41f07
Create Date: 2026-10-13 06:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e7b3c9a41d28'
down_revision = 'd5a2b8e41f07'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('feedback_submissions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('survey_answered', sa.Boolean(), nullable=False),
    sa.Column('survey_version', sa.String(length=10), nullable=True),
    sa.Column('inquiry_category', sa.String(length=20), nullable=True),
    sa.Column('inquiry_body', sa.Text(), nullable=True),
    sa.Column('reply_wanted', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('feedback_submissions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_feedback_submissions_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_feedback_submissions_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_feedback_submissions_created_at'), ['created_at'], unique=False)

    op.create_table('feedback_answers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('submission_id', sa.Integer(), nullable=False),
    sa.Column('question_no', sa.Integer(), nullable=False),
    sa.Column('choice_key', sa.String(length=20), nullable=False),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['submission_id'], ['feedback_submissions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('submission_id', 'question_no', name='uq_feedback_answers_submission_question')
    )
    with op.batch_alter_table('feedback_answers', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_feedback_answers_submission_id'), ['submission_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_feedback_answers_question_no'), ['question_no'], unique=False)


def downgrade():
    # アンケート用に作った2つのテーブルだけを消す（他のテーブルには触れない）
    with op.batch_alter_table('feedback_answers', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_feedback_answers_question_no'))
        batch_op.drop_index(batch_op.f('ix_feedback_answers_submission_id'))
    op.drop_table('feedback_answers')

    with op.batch_alter_table('feedback_submissions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_feedback_submissions_created_at'))
        batch_op.drop_index(batch_op.f('ix_feedback_submissions_status'))
        batch_op.drop_index(batch_op.f('ix_feedback_submissions_user_id'))
    op.drop_table('feedback_submissions')
