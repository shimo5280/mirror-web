"""
ops/sanitize.py ── 記録・メールに入れる文から、個人情報や秘密を消す
------------------------------------------------------------
メールアドレス・アドレス（URL）・接続先の文字列・合言葉・長いランダムな文字列・IPアドレスを伏せ字にし、
1行・300文字までにする。
"""

import re

_PATTERNS = [
    (re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+"), "[アドレス]"),           # http://… postgres://… など（中に秘密が入りうる）
    (re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+"), "[メールアドレス]"),
    (re.compile(r"\bmrt_[A-Za-z0-9_\-]+"), "[合言葉]"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[IP]"),
    (re.compile(r"[A-Za-z0-9_\-+/=.]{24,}"), "[記号列]"),                    # トークン・ハッシュ・署名など
]


def clean(text, limit=300):
    if text is None:
        return None
    s = str(text)
    for pattern, repl in _PATTERNS:
        s = pattern.sub(repl, s)
    s = " ".join(s.split())  # 改行・連続した空白を1つに
    return s[:limit] or None
