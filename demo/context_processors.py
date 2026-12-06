from django.conf import settings
from django.urls import reverse

from .accounts import DEMO_PASSWORD, ROLES, role_for_number


def demo(request):
    """デモ環境の画面上部の案内とログイン画面に使う値（デモ環境以外では何も追加しない）。"""
    if not getattr(settings, "DEMO_MODE", False):
        return {}
    user = getattr(request, "user", None)
    current = role_for_number(user.employee_number) if user is not None and user.is_authenticated else None
    return {
        "demo_mode": True,
        "demo_roles": ROLES,
        "demo_password": DEMO_PASSWORD,
        "demo_current_role": current,
        # static/js/demo.js が使う URL
        "demo_js_config": {
            "loginUrl": reverse("demo:login"),
            "logoutUrl": reverse("accounts:logout"),
            "guideUrl": reverse("demo:guide"),
            "resetUrl": reverse("demo:reset"),
        },
    }
