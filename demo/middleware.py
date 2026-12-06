"""デモ環境で日付が変わったら、最初のアクセスでデモデータを作り直す。

settings.MIDDLEWARE の先頭（SessionMiddleware より前）に置く。作り直すとセッションも消えるため、
セッションを読む前に行う。DEMO_MODE=False の環境では何もしない。
"""

import logging

from django.conf import settings
from django.utils import timezone

from .seed import reset_if_new_day

logger = logging.getLogger(__name__)


class DemoDailyResetMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        # このプロセスで確認済みの日付。確認はプロセスごとに1日1回だけ行う。
        self.checked_on = None

    def __call__(self, request):
        if getattr(settings, "DEMO_MODE", False) and getattr(settings, "DEMO_DAILY_RESET", False):
            today = timezone.localdate()
            if self.checked_on != today:
                # 失敗しても、毎回のアクセスで重い作り直しを繰り返さないよう、先に確認済みにする。
                # 失敗した場合は、画面の「デモデータを初期化」か seed_demo コマンドで作り直せる。
                self.checked_on = today
                try:
                    reset_if_new_day()
                except Exception:
                    logger.exception("デモデータを作り直せませんでした。")
        return self.get_response(request)
