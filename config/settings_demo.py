"""デモプレイ用の設定（採用担当者などが機能を試すための、本来のデータと分けた環境）。

使い方（プロジェクト直下で実行）：

    python manage.py seed_demo --settings=config.settings_demo
    python manage.py runserver --settings=config.settings_demo

- DB と番号保全台帳は、開発用（db.sqlite3・.local/numbering-ledger.json）とは別のファイルを使う。
  デモの操作やデータの初期化が、開発用のデータに影響しない。
- 架空の部署・社員・約3か月分の勤怠・修正申請・通知を自動で作成する（demo/seed.py）。
- ログイン画面と各画面上部に、役割（区分）ごとのワンクリックログインを表示する。
- 日付が変わって最初のアクセスで、デモデータを作り直す（DEMO_DAILY_RESET）。
"""

import os
from pathlib import Path

from .settings import *  # noqa: F401,F403
from .settings import BASE_DIR, DATABASES as _BASE_DATABASES

import copy

DEMO_MODE = True

DATABASES = copy.deepcopy(_BASE_DATABASES)
DATABASES["default"]["NAME"] = Path(
    os.getenv("DJANGO_DEMO_SQLITE_PATH", str(BASE_DIR / "db-demo.sqlite3"))
)

DEMO_STATE_DIR = Path(os.getenv("DJANGO_DEMO_STATE_DIR", str(BASE_DIR / ".local" / "demo")))
NUMBERING_LEDGER_PATH = DEMO_STATE_DIR / "numbering-ledger.json"

# 日付が変わって最初のアクセスで、デモデータを今日の日付に合わせて作り直す。
# 「前月の月次確定」などのシナリオが、いつ試しても同じ状態で始まるようにするため。
DEMO_DAILY_RESET = os.getenv("DJANGO_DEMO_DAILY_RESET", "True").lower() == "true"

# 画面の「デモデータを初期化」ボタンを、連続して押せない間隔（秒）。
# 自動デモの「初期化してもう一度再生」で続けて使えるよう、短めにしている。
DEMO_RESET_INTERVAL_SECONDS = 10

# デモでは試行回数の制限で締め出されると試せなくなるため、ロックまでの回数を緩める。
AXES_FAILURE_LIMIT = 20
