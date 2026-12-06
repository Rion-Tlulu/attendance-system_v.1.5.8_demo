"""デモプレイの画面：テストシナリオ一覧、区分（役割）のワンクリックログイン、データの初期化。

どれもデモ環境（settings.DEMO_MODE=True）だけで使える。それ以外の環境では 404 を返す。
"""

from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .accounts import DEMO_PASSWORD, ROLES, ROLES_BY_KEY
from .scenarios import autoplay_playlist, autoplay_scripts, build_categories
from .seed import DemoSeedError, reset_demo_data, seconds_since_last_reset, seeded_on


def demo_only(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not getattr(settings, "DEMO_MODE", False):
            raise Http404("デモ環境ではありません。")
        return view(request, *args, **kwargs)
    return wrapper


@never_cache
@demo_only
@require_GET
def guide(request):
    """デモの使い方と、区分ごとのテストシナリオ（自動再生つき）。"""
    categories = build_categories()
    scripts = autoplay_scripts(categories)
    return render(request, "demo/guide.html", {
        "categories": categories,
        "autoplay_scripts": scripts,
        "autoplay_playlist": autoplay_playlist(scripts),
        "roles": ROLES,
        "password": DEMO_PASSWORD,
        "seeded_on": seeded_on(),
        "scenario_count": sum(len(category["scenarios"]) for category in categories),
    })


@never_cache
@demo_only
@require_POST
def role_login(request):
    """デモの区分（役割）を選んでログインする。パスワード入力を省くだけで、権限の確認は通常どおり。"""
    role = ROLES_BY_KEY.get(request.POST.get("role", ""))
    if role is None:
        messages.error(request, "区分を選び直してください。")
        return redirect("demo:guide")
    user = get_user_model().objects.filter(employee_number=role.number).first()
    if user is None or not user.is_active:
        logout(request)
        messages.error(
            request,
            f"「{role.label}」のアカウントが利用できません。デモデータを初期化してからお試しください。",
        )
        return redirect("demo:guide")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        target = reverse("management:home") if user.is_business_admin else reverse("attendance:home")
    if user.must_change_password:
        target = reverse("accounts:password_change")
    return redirect(target)


@never_cache
@demo_only
@require_POST
def reset(request):
    """デモデータを初期状態に戻す（全員のログインも解除される）。"""
    elapsed = seconds_since_last_reset()
    interval = getattr(settings, "DEMO_RESET_INTERVAL_SECONDS", 10)
    if elapsed is not None and elapsed < interval:
        messages.warning(request, f"少し前に初期化したばかりです。{interval}秒ほど待ってからお試しください。")
        return redirect("demo:guide")
    try:
        reset_demo_data()
    except DemoSeedError as exc:
        messages.error(request, str(exc))
        return redirect("demo:guide")
    # DB のセッションは消えているため、手元のセッションも新しくする。
    logout(request)
    messages.success(request, "デモデータを初期状態に戻しました。")
    return redirect("demo:guide")
