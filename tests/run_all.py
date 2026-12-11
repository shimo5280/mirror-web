"""
mirror-web の点検（テスト）をまとめて動かす
============================================================
使い方（mirror-web フォルダで）：
    python tests/run_all.py            … 全部（画面を実際に動かす点検を含む。10分ほど）
    python tests/run_all.py --quick    … 画面を動かす点検を除く（2〜3分）
    python tests/run_all.py t32        … 名前に「t32」を含む点検だけ

安全のための決まり：
  ・mirror-web をそのまま使わず、一時フォルダに「写し」を作って、その中で点検する
  ・写しには mirror.db（会員のデータ）・.env（パスワード類）を入れない。点検用の空のデータベースを毎回新しく作る
  ・本物のメールは送らない。本番のデータベース（DATABASE_URL）・Cloudinary にはつながない
  ・点検が終わったら、写しは消す
  → お手元の mirror-web・会員データ・本番には、何も変更を加えません
"""

import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)          # mirror-web
PY = sys.executable

# 点検の一覧：(ファイル名, 何の点検か, 用意する会員, 画面を動かすか)
#   会員 "abc"   … a@example.com / b@example.com / c@example.com（パスワード apass1234 など）
#   会員 "old"   … old@example.com（案内済み） / first@example.com（初回案内まだ）
TESTS = [
    ("t25_26_registration.py", "変更25・26  メール確認つきの新規登録", "old", False),
    ("t27_check.py",           "変更27  共通の会員ID・既存会員の確認", "old", False),
    ("t27_stage1.py",          "変更27  アプリ用ログイン（トークン）", "abc", False),
    ("t28_server.py",          "変更28  画像の持ち主の印（サーバー側）", "abc", False),
    ("t28_browser.py",         "変更28  会員ごとの画像の分け方（画面）", "abc", True),
    ("t29_browser.py",         "変更29  ログアウト時の作業データ削除（画面）", "abc", True),
    ("t30_ops.py",             "変更30  運営管理①（警告・メール・/healthz）", "abc", False),
    ("t31_ops.py",             "変更31  運営管理②（容量・負荷）", "abc", False),
    ("t32_ops.py",             "変更32  運営管理③（会員数・利用状況・週次報告）", "abc", False),
    ("t33_ops.py",             "変更33  退会後の利用者数・週次報告の鮮度", "abc", False),
    ("t34_browser.py",         "変更34  背景透明化：画像の表示とブラシの大きさ（画面）", "abc", True),
    ("t35_browser.py",         "変更35  クローゼットの使い方（チュートリアル）（画面）", "abc", True),
    ("t36_browser.py",         "変更36  背景透明化：タップで選ぶ範囲選択（画面）", "abc", True),
    ("t37_browser.py",         "変更37  背景透明化：下の段とめくって出す操作の板（画面）", "abc", True),
    ("t38_browser.py",         "変更38・39  背景透明化：AIで切り抜く・ボタンの並び（画面）", "abc", True),
    ("t40_terms.py",           "変更40  利用規約・プライバシーポリシー 第2.0版・ログイン中の会員への再同意", "abc", False),
    ("t44_announcements.py",   "変更44  お知らせ画面の見た目と動き（画面）", "abc", True),
]

MEMBERS = {
    "abc": [("a@example.com", "apass1234", 1), ("b@example.com", "bpass1234", 1), ("c@example.com", "cpass1234", 1)],
    "old": [("old@example.com", "oldpass123", 1), ("first@example.com", "firstpass1", 0)],
}
BEFORE_27 = "j7d4f0b82c35"   # 会員を入れる時点（変更26まで）。そのあと最新まで上げて、既存会員が残るかも確かめる

SKIP_NAMES = {".env", ".git", "__pycache__", "instance", "node_modules", ".venv", "venv"}
# 環境変数のうち、本番・メール・外部サービスにつながるものは、点検では消しておく
DROP_ENV_PREFIXES = ("DATABASE_URL", "MAIL_", "CLOUDINARY", "RENDER", "OPS_", "APP_BASE_URL", "GOOGLE_", "APPLE_")


def child_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith(DROP_ENV_PREFIXES)}
    env["FLASK_APP"] = "app.py"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def make_copy():
    work = tempfile.mkdtemp(prefix="mirror_test_")
    dst = os.path.join(work, "mirror-web")

    def ignore(_dir, names):
        return [n for n in names if n in SKIP_NAMES or n.endswith((".db", ".db-journal", ".pyc"))]
    shutil.copytree(ROOT, dst, ignore=ignore)
    return work, dst


def flask(dst, *args):
    return subprocess.run([PY, "-m", "flask", *args], cwd=dst, env=child_env(),
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def prepare_db(dst, members):
    for name in os.listdir(dst):
        if name.endswith(".db"):
            os.remove(os.path.join(dst, name))
    r = flask(dst, "db", "upgrade", BEFORE_27)
    if r.returncode != 0:
        return "データベースの用意に失敗しました：\n" + (r.stderr or r.stdout)[-1500:]
    from werkzeug.security import generate_password_hash
    # 点検用の会員は「今の版の規約に同意済み」で用意する（版は auth.py の CURRENT_TERMS_VERSION から読む）
    with open(os.path.join(dst, "auth.py"), encoding="utf-8") as f:
        ver = re.search(r'CURRENT_TERMS_VERSION = "([^"]+)"', f.read()).group(1)
    con = sqlite3.connect(os.path.join(dst, "mirror.db"))
    for email, pw, onboard in MEMBERS[members]:
        con.execute("insert into users(email,password_hash,auth_provider,onboarding_completed,terms_agreed_version,"
                    "terms_agreed_at,created_at) values(?,?,'email',?,?,'2026-11-01',datetime('now'))",
                    (email, generate_password_hash(pw), onboard, ver))
    con.commit()
    con.close()
    r = flask(dst, "db", "upgrade")
    if r.returncode != 0:
        return "データベースを最新にできませんでした：\n" + (r.stderr or r.stdout)[-1500:]
    return None


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def playwright_ready():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


def run_one(dst, fname, browser):
    script = os.path.join(dst, "tests", fname)
    server = None
    try:
        if browser:
            port = free_port()
            server = subprocess.Popen([PY, "-m", "flask", "run", "-p", str(port)], cwd=dst, env=child_env(),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(40):
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                    break
                except OSError:
                    time.sleep(0.5)
            arg = "http://127.0.0.1:%d" % port
        else:
            arg = dst
        r = subprocess.run([PY, "-W", "ignore", "-u", script, arg], cwd=dst, env=child_env(),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300 if browser else 900)
        out = r.stdout or ""
        ok = [l for l in out.splitlines() if l.startswith("OK")]
        ng = [l for l in out.splitlines() if l.startswith("NG")]
        crashed = r.returncode != 0 and not ng
        return len(ok), ng, (r.stderr or "")[-1500:] if crashed else ""
    except subprocess.TimeoutExpired:
        return 0, [], "時間切れ（画面の点検は5分・ほかは15分）。もう一度、その点検だけを動かしてみてください（例：python tests/run_all.py t28_browser）"
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except Exception:  # noqa: BLE001
                server.kill()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    quick = "--quick" in sys.argv
    tests = [t for t in TESTS if not args or any(a in t[0] for a in args)]
    if not tests:
        print("その名前の点検はありません。")
        return 2
    print("mirror-web の点検を始めます（お手元のファイル・会員データには触れません）")
    need_browser = any(t[3] for t in tests) and not quick
    browser_ok = playwright_ready() if need_browser else False
    if need_browser and not browser_ok:
        print("※ 画面を動かす点検は省きます（playwright と chromium が入っていないため）。")
        print("   入れる場合：pip install playwright → python -m playwright install chromium")
    work, dst = make_copy()
    results = []
    try:
        for fname, title, members, browser in tests:
            if browser and (quick or not browser_ok):
                results.append((title, "省略", 0, [], ""))
                continue
            print("・%s … " % title, end="", flush=True)
            err = prepare_db(dst, members)
            if err:
                print("用意に失敗")
                results.append((title, "失敗", 0, [], err))
                continue
            t0 = time.time()
            n_ok, ng, crash = run_one(dst, fname, browser)
            state = "合格" if (n_ok and not ng and not crash) else "不合格"
            print("%s（%d件・%d秒）" % (state, n_ok + len(ng), time.time() - t0))
            results.append((title, state, n_ok, ng, crash))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print("\n" + "=" * 60)
    total_ok = sum(r[2] for r in results)
    total_ng = sum(len(r[3]) for r in results)
    for title, state, n_ok, ng, crash in results:
        mark = {"合格": "○", "省略": "－"}.get(state, "×")
        print("%s %s：%s%s" % (mark, title, state, "（%d件）" % (n_ok + len(ng)) if state != "省略" else ""))
        for line in ng:
            print("      " + line)
        if crash:
            print("      途中で止まりました：\n" + "\n".join("        " + l for l in crash.splitlines()[-12:]))
    bad = [r for r in results if r[1] not in ("合格", "省略")]
    print("=" * 60)
    print("合計：%d件 合格 ／ %d件 不合格%s" % (total_ok, total_ng, "" if not bad else "　→ ×の点検を確認してください"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
