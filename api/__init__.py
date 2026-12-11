"""
api/ ── アプリ版（Android・iOS）から呼ぶ共通の入口（/api/v1/…）
------------------------------------------------------------
・すべて JSON で受け取り、JSON で返す
・会員の確認は合言葉（Authorization: Bearer …）で行う（common/auth.py）
・クッキーを使わないので、なりすまし送信対策（CSRF）の対象外にする（合言葉は自動では送られないため）
・Web版の画面・ログインには影響しない（Web版はこれまでどおり auth.py の画面とクッキー）
仕様は docs/API仕様書_v1.md を参照。
"""

from flask import Blueprint

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")

from api import auth_api  # noqa: E402,F401  入口を登録する
