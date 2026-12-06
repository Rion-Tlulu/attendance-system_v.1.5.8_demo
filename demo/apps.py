from django.apps import AppConfig


class DemoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "demo"
    verbose_name = "デモプレイ"

    def ready(self):
        # 起動時の確認（デモ環境を公開ホストで動かさない）を登録する
        from . import checks  # noqa: F401
