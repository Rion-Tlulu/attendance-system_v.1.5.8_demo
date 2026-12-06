"""デモプレイ用のデータを作り直す（デモ環境の DB だけが対象）。

    python manage.py seed_demo --settings=config.settings_demo
"""

from django.core.management.base import BaseCommand, CommandError

from demo.accounts import DEMO_PASSWORD, ROLES
from demo.seed import DemoSeedError, reset_demo_data


class Command(BaseCommand):
    help = "デモ用 DB を空にして、架空の部署・社員・勤怠・修正申請を作り直します。"

    def handle(self, *args, **options):
        try:
            summary = reset_demo_data(migrate=True)
        except DemoSeedError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(
            f"デモデータを作成しました（{summary.today:%Y-%m-%d} 基準）："
            f"部署 {summary.departments}件、社員 {summary.employees}人、勤務 {summary.work_sessions}件、"
            f"修正申請 {summary.corrections}件、月次確定 {summary.finalized_months}件"
        ))
        for note in summary.notes:
            self.stdout.write(f"  ※{note}")
        self.stdout.write("ログインできる区分（パスワードはすべて " + DEMO_PASSWORD + "）：")
        for role in ROLES:
            person = role.person
            self.stdout.write(f"  {role.label}：{role.number}（{person.last_name} {person.first_name}）")
        self.stdout.write("起動：python manage.py runserver --settings=config.settings_demo")
        self.stdout.write("案内：http://127.0.0.1:8000/demo/")
