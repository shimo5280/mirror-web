"""
common/member_ids.py ── 会員ID（users.id）の決まりごと
------------------------------------------------------------
会員ID ＝ users.id（今までどおり）。Web版・Android版・iOS版で共通の、会員を表す番号。

  ・新しい会員ができたとき（メール認証の本登録など）に、データベースが番号を1つ発行する
  ・既存の会員の番号は変えない
  ・メールアドレスやパスワードを変えても、番号は変わらない（番号とメール・パスワードは別の列）
  ・完全削除された会員の番号は retired_member_ids に記録し、別の会員に二度と使わない
  ・今後、端末内・サーバー上のストレージは、この番号に結びつける

番号を「画面やアプリから受け取って使う」ことはしない。会員IDは、必ずサーバーがログイン状態
（Web＝ログインのクッキー、アプリ＝トークン）から決める（common/auth.py）。
"""

from datetime import datetime

from sqlalchemy import event, func, select

from common.models import RetiredMemberId
from extensions import db
from models import User


def retire(user_id):
    """完全削除する会員の番号を「使い終わった番号」として記録する（呼び出し側で commit する）。"""
    if user_id is None:
        return
    if db.session.get(RetiredMemberId, user_id) is None:
        db.session.add(RetiredMemberId(user_id=user_id, retired_at=datetime.utcnow()))


def is_retired(user_id):
    return db.session.get(RetiredMemberId, user_id) is not None


@event.listens_for(User, "before_insert")
def _no_reuse_on_sqlite(mapper, connection, target):
    """手元の SQLite だけ：新しい会員の番号を「今ある番号・使い終わった番号のどれよりも大きい番号」にする。

    SQLite は、いちばん大きい番号の行を消すと、その番号を次に使うことがあるため。
    本番の PostgreSQL は、番号を発行する仕組み（シーケンス）がもともと再利用しないので、何もしない
    （ここで番号を決めてしまうと、PostgreSQL の番号の発行とずれて、かえって問題になるため）。
    """
    if target.id is not None or connection.dialect.name != "sqlite":
        return
    top_user = connection.execute(select(func.max(User.__table__.c.id))).scalar() or 0
    top_retired = connection.execute(
        select(func.max(RetiredMemberId.__table__.c.user_id))
    ).scalar() or 0
    target.id = max(top_user, top_retired) + 1
