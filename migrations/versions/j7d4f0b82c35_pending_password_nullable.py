"""pending_registrations.password_hash を空でもよい列にする

仮登録の段階では、パスワードを保存しないようにした（本人確認のリンクを開いたあとに決めてもらう）。
そのため、仮登録の表の password_hash を「空でもよい」に変えるだけのマイグレーション。
列も行も削除しない。ほかのテーブル（users など）には触れない。

Revision ID: j7d4f0b82c35
Revises: i5c3e9a71b24
Create Date: 2026-12-05 19:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'j7d4f0b82c35'
down_revision = 'i5c3e9a71b24'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('pending_registrations') as batch_op:
        batch_op.alter_column('password_hash', existing_type=sa.String(length=255), nullable=True)


def downgrade():
    # 元に戻す前に、パスワードの無い仮登録（＝この変更のあとに作られた仮登録）を消す
    # （空の行が残っていると「空ではいけない列」に戻せないため。仮登録は24時間で消える一時的な情報）
    op.execute("DELETE FROM pending_registrations WHERE password_hash IS NULL")
    with op.batch_alter_table('pending_registrations') as batch_op:
        batch_op.alter_column('password_hash', existing_type=sa.String(length=255), nullable=False)
