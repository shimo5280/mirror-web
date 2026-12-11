"""
common/ ── 共通基盤（Web無料版・Android有料版・iOS有料版で共通に使うもの）
------------------------------------------------------------
ここには「どのアプリから使っても同じ」処理だけを置く。Web無料版の画面・導線の処理は置かない。

  models.py      共通基盤の表（api_tokens：アプリのログイン用の合言葉 ／ retired_member_ids：使い終わった会員ID）
  member_ids.py  会員ID（users.id）の決まりごと。退会した会員のIDを再利用しない仕組み
  tokens.py      アプリ版のログイン用の合言葉（トークン）を作る・確かめる・無効にする
  auth.py        「今の通信は、どの会員か」をサーバー側で安全に決める（アプリ＝トークン）
  storage_owner.py  端末内ストレージの持ち主の印（会員ID＋保存領域ID）。第2段階
                 （models.py の storage_scopes：このデータベースの保存領域ID）

会員の表（users）・会員登録・メール認証・退会・パスワード再設定は、これまでどおり
models.py / auth.py / registration.py / account.py（プロジェクト直下）にあり、共通基盤からもそのまま使う。
アプリから呼ぶ入口（API）は api/ に置く。
"""
