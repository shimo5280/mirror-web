"""
ops/catalog.py ── 異常の種類と、警告メールに書く日本語の説明
------------------------------------------------------------
  severity（緊急度）：critical＝緊急（1件でもすぐ通知） ／ warning＝警告 ／ info＝注意
  immediate：True なら1件でも警告にする。False なら「○分間に○件」（管理画面で変更可）を超えたら警告。
原因が分かっていないものは、推測で断定しない書き方にする。
"""

SEVERITY_LABELS = {"critical": "緊急", "warning": "警告", "info": "注意"}
SEVERITY_HINT = {
    "critical": "すぐに確認が必要です",
    "warning": "数時間〜数日以内に確認してください",
    "info": "急ぎではありません",
}

INVESTIGATE = (
    "原因はまだ分かっていません。メールの下の「調査用の情報」をそのまま ChatGPT や Claude Code に貼り付けて、"
    "原因を調べてもらってください。"
)

# resolve（解消の判断のしかた）
#   "quiet"     ：決めた時間、新しい発生が無ければ「新たな異常は検知されていません」とする（復旧を確かめたわけではない）
#   "confirmed" ：データベースの異常。見回り（データベースを使う処理）が成功したので、つながることを確かめられる
#   "check"     ：容量・負荷。点検で数値が基準を下回ったことを確かめたときだけ「解消を確認」とする
# impact：放置した場合に想定される影響（容量・負荷の警告メールに書く）

CATALOG = {
    "db_unavailable": {
        "severity": "critical", "immediate": True, "resolve": "confirmed",
        "title": "データベースにつながりません",
        "system": "データベース（Render PostgreSQL）",
        "explain": "サーバーがデータベースに接続できませんでした。この間、ログイン・新規登録・管理画面などが使えない可能性があります。",
        "action": "Render の管理画面で、データベース（PostgreSQL）が「Available」になっているか確認してください。"
                  "停止・期限切れ・容量不足・メンテナンスなどが考えられますが、原因はまだ確定していません。" + INVESTIGATE,
    },
    "data_integrity": {
        "severity": "critical", "immediate": True, "resolve": "quiet",
        "title": "会員データのつながりに矛盾が見つかりました",
        "system": "会員管理（共通基盤）",
        "explain": "本来あり得ない会員データの状態を見つけたため、その処理を止めました（例：アプリのログイン用の合言葉が、存在しない会員を指している）。"
                   "ほかの会員の情報が表示されることは防いでいます。",
        "action": "すぐに利用者へ被害が出る状態ではありませんが、原因の調査が必要です。" + INVESTIGATE,
    },
    "admin_login_locked": {
        "severity": "critical", "immediate": True, "resolve": "quiet",
        "title": "管理者ログインで失敗が続いたため、一時的に止めました",
        "system": "管理者ログイン（/admin/login）",
        "explain": "管理者ログインのパスワード違いが続いたため、その接続元からのログインを一時的に止めました。",
        "action": "ご自身の入力ミスでなければ、第三者が管理画面に入ろうとしている可能性があります（断定はできません）。"
                  "心当たりがなければ、管理者のパスワードを長く推測されにくいものに変えることを検討してください。",
    },
    "member_login_locked": {
        "severity": "warning", "immediate": False, "resolve": "quiet",
        "title": "会員ログインの一時停止が多く起きています",
        "system": "会員ログイン（Web版・アプリ版）",
        "explain": "パスワード違いが続いて一時停止になる会員ログインが、短い時間に何件も起きています。"
                   "多くの会員のパスワードを試す攻撃の可能性もありますが、断定はできません。",
        "action": "続くようなら、管理画面の警告の回数を見て様子を確認してください。" + INVESTIGATE,
    },
    "mail_failed": {
        "severity": "warning", "immediate": True, "resolve": "quiet",
        "title": "メールを送れませんでした",
        "system": "メール送信（Gmail）",
        "explain": "新規登録の確認メール・パスワード再設定メール・お問い合わせ通知のいずれかを送れませんでした。"
                   "利用者が登録やパスワード再設定を完了できない可能性があります。",
        "action": "Render の環境変数（MAIL_USERNAME・MAIL_PASSWORD）と、Gmail のアプリパスワードが有効かを確認してください。"
                  "Gmail の1日の送信上限に達した可能性もあります（断定はできません）。",
    },
    "config_missing": {
        "severity": "warning", "immediate": True, "resolve": "quiet",
        "title": "サーバーの設定が足りません",
        "system": "サーバーの設定（Render の環境変数）",
        "explain": "必要な設定（例：APP_BASE_URL）が無いため、一部の機能（確認メールのリンク作成など）が動きませんでした。",
        "action": "Render の環境変数を確認してください。下の「調査用の情報」に、足りない設定の名前が書かれています。",
    },
    "server_error": {
        "severity": "warning", "immediate": False, "resolve": "quiet",
        "title": "画面・処理で予期しないエラーが続いています",
        "system": "Web版・アプリ用の入口（画面の処理）",
        "explain": "ある画面または処理で、予期しないエラーが続けて起きています。利用者には「エラー」の画面が出ている可能性があります。",
        "action": "直前に変更を反映した場合は、その変更が関係している可能性があります（断定はできません）。" + INVESTIGATE,
    },
    "app_error": {
        "severity": "warning", "immediate": False, "resolve": "quiet",
        "title": "処理の失敗が続いています",
        "system": "会員管理・お問い合わせなど（サーバーの処理）",
        "explain": "サーバーの処理（退会の手続き・本登録・通知の準備など）で、失敗が続けて起きています。",
        "action": INVESTIGATE,
    },
    # ---- 運営管理②：容量・負荷（severity は点検の結果で「警告」か「緊急」になる） ----
    "db_capacity": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "データベースの容量が上限に近づいています",
        "system": "データベース（Render PostgreSQL）の容量",
        "explain": "データベースの使用容量が、運営管理の画面で設定した契約上の上限の基準を超えました。",
        "impact": "上限に達すると、新規登録・お問い合わせ・お知らせなど、データベースに書き込む機能が止まるおそれがあります。",
        "action": "Render の管理画面で、データベースの容量（プラン）を増やすかどうかを検討してください。"
                  "急に増えている場合は、増え方の原因の調査が必要です（運営管理の画面で容量の推移を確認できます）。",
    },
    "cloudinary_usage": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "Cloudinary（画像置き場）の利用量が上限に近づいています",
        "system": "Cloudinary（画像の保存・配信）",
        "explain": "Cloudinary の今月の利用量（クレジット）が、上限の基準を超えました。",
        "impact": "上限に達すると、画像の表示・アップロードができなくなるおそれがあります（ショップの服・共通画像など）。",
        "action": "Cloudinary の管理画面（Usage）で内訳（保存・配信・変換）を確認し、プランの変更を検討してください。"
                  "月の初めに利用量はリセットされます（保存容量は除く）。",
    },
    "memory_high": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "サーバーのメモリ使用率が高くなっています",
        "system": "サーバー（Render の Web サービス）のメモリ",
        "explain": "サーバーのメモリ使用率が基準を超えました（コンテナ全体の簡易測定）。",
        "impact": "メモリが足りなくなると、サーバーが自動で再起動され、その間ミラーが使えなくなるおそれがあります。",
        "action": "Render の管理画面（Metrics）でメモリのグラフを確認してください。上がり続けている場合はプランの変更か、"
                  "原因の調査が必要です。" ,
    },
    "cpu_high": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "サーバーのCPU使用率が高い状態が続いています",
        "system": "サーバー（Render の Web サービス）のCPU",
        "explain": "サーバーのCPU使用率が、3回続けて（約15分間）基準を超えました（コンテナ全体の5分平均の簡易測定）。",
        "impact": "画面の表示や保存が遅くなり、ひどい場合は応答しなくなるおそれがあります。",
        "action": "Render の管理画面（Metrics）でCPUのグラフを確認してください。アクセス数が増えていないかも確認してください。",
    },
    "slow_response": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "サーバーの応答が遅くなっています",
        "system": "サーバーの応答時間",
        "explain": "直近5分間の応答時間（遅いほうから5%の値）が基準を超えました。",
        "impact": "利用者の画面がなかなか表示されず、操作できない状態になるおそれがあります。",
        "action": "Render の管理画面（Metrics）で、CPU・メモリ・アクセス数のグラフを確認してください。" + INVESTIGATE,
    },
    "request_spike": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "アクセスが急に増えています",
        "system": "サーバーへのアクセス数",
        "explain": "直近5分間のアクセス数が、ふだん（過去7日間の中央値）より大きく増えています。"
                   "宣伝などで利用者が増えた場合もありますが、機械的な大量アクセスの可能性もあります（断定はできません）。",
        "impact": "続くと応答が遅くなったり、サーバーの負荷や費用が増えたりするおそれがあります。",
        "action": "心当たり（宣伝・紹介など）があるかを確認してください。無い場合は、Render の管理画面（Logs）でアクセス元を確認してください。",
    },
    "check_failed": {
        "severity": "warning", "immediate": True, "resolve": "check",
        "title": "運営管理の定期点検ができていません",
        "system": "運営管理の定期点検（容量・負荷／会員・利用状況の集計／週次報告）",
        "explain": "定期点検が3回続けて失敗しました。この間、容量・負荷の異常に気づけない、または会員・利用状況の集計や週次報告が止まっている状態です。",
        "impact": "容量の不足や負荷の増加に気づくのが遅れる、または集計の数字が古いままになるおそれがあります。",
        "action": "運営管理の画面で、どの点検が失敗しているか（理由）を確認してください。" + INVESTIGATE,
    },
}


def info(kind):
    return CATALOG.get(kind) or {
        "severity": "warning", "immediate": False, "resolve": "quiet",
        "title": "異常が起きています（種類：%s）" % kind,
        "system": "不明", "explain": "", "action": INVESTIGATE,
    }
