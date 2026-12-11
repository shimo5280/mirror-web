"""add common account tables (pending_registrations, user_identities, users.email_verified_at)

共通アカウントとメール認証のための「追加だけ」のマイグレーション。
  ・新しいテーブル pending_registrations（仮登録）を作る
  ・新しいテーブル user_identities（Google・Appleのログイン方法の管理）を作る
  ・users に email_verified_at（メール確認済みの日時。空でもよい）を1列足す
既存のテーブルの行（会員情報など）は、削除も書き換えもしない。
既存の会員の email_verified_at は空（NULL）のまま。

Revision ID: i5c3e9a71b24
Revises: h4a1c7e52d93
Create Date: 2026-12-05 19:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'i5c3e9a71b24'
down_revision = 'h4a1c7e52d93'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('pending_registrations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('terms_agreed_version', sa.String(length=20), nullable=False),
    sa.Column('terms_agreed_at', sa.DateTime(), nullable=False),
    sa.Column('token_nonce', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('last_sent_at', sa.DateTime(), nullable=True),
    sa.Column('send_count', sa.Integer(), nullable=False, server_default='0'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_pending_registrations_email', 'pending_registrations', ['email'], unique=True)

    op.create_table('user_identities',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=True),
    sa.Column('email_verified', sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('last_used_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('provider', 'subject', name='uq_user_identities_provider_subject')
    )
    op.create_index('ix_user_identities_user_id', 'user_identities', ['user_id'], unique=False)

    # 既存の会員の行はそのまま。新しい列は空（NULL）で始まる
    op.add_column('users', sa.Column('email_verified_at', sa.DateTime(), nullable=True))


def downgrade():
    # 今回足したものだけを元に戻す（既存のテーブル・行には触れない）
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('email_verified_at')
    op.drop_index('ix_user_identities_user_id', table_name='user_identities')
    op.drop_table('user_identities')
    op.drop_index('ix_pending_registrations_email', table_name='pending_registrations')
    op.drop_table('pending_registrations')
