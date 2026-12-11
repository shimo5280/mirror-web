"""
extensions.py
------------------------------------------------------------
Flaskの拡張機能（DB・ログイン管理・CSRF対策）のインスタンスを
ここでまとめて作る。app.py側で `xxx.init_app(app)` して使う。

models.py と auth.py の両方から db を使うため、循環import を
避ける目的で、拡張機能のインスタンス定義だけを独立させている。
"""

from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
