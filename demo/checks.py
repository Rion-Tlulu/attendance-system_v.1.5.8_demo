"""デモ環境を誤って公開しないための確認（manage.py check・runserver の起動時に実行される）。

デモ環境は、区分を選ぶだけでパスワードなしにログインでき、だれでもデータを初期化できる。
ローカルでの確認用のため、ローカル以外のホスト名で受け付ける設定ならエラーにして起動を止める。
"""

from django.conf import settings
from django.core.checks import Error, register

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


@register()
def demo_is_local_only(app_configs, **kwargs):
    if not getattr(settings, "DEMO_MODE", False):
        return []
    public = sorted(set(settings.ALLOWED_HOSTS) - LOCAL_HOSTS)
    if not public:
        return []
    return [Error(
        "デモ環境（DEMO_MODE=True）は、ローカル以外のホスト名で受け付けられません。",
        hint=(
            "デモ環境はパスワードなしでログインでき、だれでもデータを初期化できます。"
            f"ALLOWED_HOSTS から {', '.join(public)} を外してください。"
        ),
        id="demo.E001",
    )]
