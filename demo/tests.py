"""デモプレイ（demo アプリ）のテスト。"""

import json
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.test_html_accessibility import accessibility_problems
from attendance.models import MonthlyClosing, WorkSession
from corrections.models import CorrectionRequest
from management.models import Department, EmployeeNumberHistory
from notifications.models import Notification

from .accounts import DEMO_PASSWORD, PEOPLE, ROLES_BY_KEY
from .scenarios import PLAYLIST, autoplay_playlist, autoplay_scripts, build_categories
from .seed import DemoSeedError, build_demo_data, ensure_demo_environment, proxy_day, recent_weekdays

_STATE_DIR = tempfile.TemporaryDirectory(prefix="attendance-demo-test-")


def demo_settings(**extra):
    return override_settings(
        DEMO_MODE=True, DEMO_DAILY_RESET=False, DEMO_STATE_DIR=Path(_STATE_DIR.name),
        AXES_ENABLED=False, **extra,
    )


@override_settings(AXES_ENABLED=False)
class DemoDisabledTests(TestCase):
    """デモ環境以外では、デモの画面・案内・データ作成を使えない。"""

    def test_demo_pages_are_not_found(self):
        self.assertEqual(self.client.get(reverse("demo:guide")).status_code, 404)
        self.assertEqual(self.client.post(reverse("demo:login"), {"role": "admin"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("demo:reset")).status_code, 404)

    def test_login_page_has_no_demo_panel(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertNotIn("demo-login", html)
        self.assertNotIn("demo-banner", html)
        self.assertNotIn(DEMO_PASSWORD, html)

    def test_seed_refuses_outside_demo(self):
        with self.assertRaises(DemoSeedError):
            ensure_demo_environment()
        with self.assertRaises(CommandError):
            call_command("seed_demo")

    def test_seed_refuses_development_database(self):
        with demo_settings(), mock.patch.dict(
            "django.db.connection.settings_dict",
            {"NAME": str(Path(__file__).resolve().parent.parent / "db.sqlite3")},
        ):
            with self.assertRaises(DemoSeedError):
                ensure_demo_environment()


@demo_settings()
class DemoSeedTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.summary = build_demo_data()

    def test_people_and_departments(self):
        Employee = get_user_model()
        self.assertEqual(Department.objects.count(), 4)
        self.assertEqual(Employee.objects.count(), len(PEOPLE))
        self.assertEqual(EmployeeNumberHistory.objects.count(), len(PEOPLE))
        for role in ROLES_BY_KEY.values():
            user = Employee.objects.get(employee_number=role.number)
            self.assertTrue(user.check_password(DEMO_PASSWORD))
            self.assertEqual(user.department, role.person.department)
        self.assertFalse(Employee.objects.get(employee_number="20003").is_active)
        # 有効な業務管理者は2人（03章の人数条件をちょうど満たす）
        self.assertEqual(Employee.objects.filter(is_active=True, is_business_admin=True).count(), 2)

    def test_scenario_states(self):
        statuses = {
            (item.employee.employee_number, item.status)
            for item in CorrectionRequest.objects.select_related("employee")
        }
        self.assertLessEqual({
            ("10001", "approved"), ("10001", "returned"), ("10002", "pending"),
            ("20001", "pending"), ("40001", "pending"),
        }, statuses)
        self.assertTrue(WorkSession.objects.filter(
            employee__employee_number="10003", status=WorkSession.Status.WORKING,
        ).exists())
        self.assertTrue(MonthlyClosing.objects.filter(status=MonthlyClosing.Status.FINALIZED).exists())
        # 一般社員の区分は、今日まだ出勤していない（出勤の自動デモを試せる）
        self.assertFalse(WorkSession.objects.filter(
            employee__employee_number="10001", status__in=["working", "on_break"],
        ).exists())
        self.assertTrue(Notification.objects.exists())

    def test_days_used_by_scenarios(self):
        """自動デモが前提にする勤務日の状態（demo/scenarios.py と demo/seed.py で同じ日を使う）。"""
        today = timezone.localdate()
        d1 = recent_weekdays(today)[0]
        # 修正申請のシナリオ：一般社員の d1 は、退勤まで記録された日
        self.assertTrue(WorkSession.objects.filter(
            employee__employee_number="10001", work_date=d1, status=WorkSession.Status.COMPLETED,
        ).exists())
        # 代理申請のシナリオ：利用停止中の社員の打刻漏れの日
        self.assertFalse(WorkSession.objects.filter(
            employee__employee_number="20003", work_date=proxy_day(today),
        ).exists())

    def test_every_scenario_has_autoplay(self):
        categories = build_categories()
        self.assertEqual([category["key"] for category in categories], ["employee", "admin", "rules"])
        scripts = autoplay_scripts(categories)
        actions = {"login", "logout", "go", "say", "type", "fill", "check", "click", "waitFor", "remember"}
        for category in categories:
            for scenario in category["scenarios"]:
                with self.subTest(scenario=scenario["id"]):
                    self.assertTrue(scenario["steps"])
                    self.assertTrue(scenario["check"])
                    # 初期状態のデモデータでは、すべてのシナリオを自動で再生できる
                    self.assertIsNone(scenario.get("missing"))
                    self.assertIn(scenario["id"], scripts)
                    remembered = set()
                    for step in scenario["autoplay"]:
                        self.assertIn(step["do"], actions)
                        if step["do"] in {"login", "go"}:
                            self.assertTrue(step.get("next") or step.get("url"))
                        if step["do"] == "remember":
                            remembered.add(step["as"])
                        # 「{{名前}}」は、先に remember で覚えた値だけを使う
                        for name in re.findall(r"\{\{(\w+)\}\}", str(step.get("value", ""))):
                            self.assertIn(name, remembered)

    def test_scenario_without_its_data_is_played_after_reset(self):
        """前提の申請を処理済みでも、自動デモは消えずに「初期化して自動で動かす」になる。"""
        CorrectionRequest.objects.filter(employee__employee_number="10002").update(
            status=CorrectionRequest.Status.APPROVED,
        )
        response = self.client.get(reverse("demo:guide"))
        script = response.context["autoplay_scripts"]["admin-approve"]
        self.assertTrue(script["needsReset"])
        self.assertContains(response, "初期化して自動で動かす")
        self.assertFalse(response.context["autoplay_scripts"]["admin-reject"]["needsReset"])

    def test_playlist_covers_every_scenario_once(self):
        scripts = autoplay_scripts(build_categories())
        playlist = autoplay_playlist(scripts)
        self.assertEqual(sorted(playlist), sorted(scripts))
        self.assertEqual(len(playlist), len(set(playlist)))
        self.assertEqual(playlist, PLAYLIST)

    # -- 画面 ------------------------------------------------------------

    def test_guide_page(self):
        response = self.client.get(reverse("demo:guide"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for label in ("一般社員の機能", "業務管理者の機能", "業務ルール・セキュリティの確認", "自動で動かす"):
            self.assertIn(label, html)
        self.assertIn("rules-two_admins", response.context["autoplay_scripts"])
        # 自動再生の手順は JSON として画面に埋め込む（static/js/demo.js が読む）
        start = html.index('id="demo-autoplay-scripts"')
        payload = html[html.index(">", start) + 1:html.index("</script>", start)]
        self.assertIn("employee-clock", json.loads(payload))
        self.assertIn('id="demo-autoplay-playlist"', html)
        self.assertIn("data-demo-autoplay-all", html)
        self.assertEqual(accessibility_problems(html), [])

    def test_login_page_lists_roles(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn("demo-login", html)
        self.assertIn(DEMO_PASSWORD, html)
        self.assertIn("demo-config", html)
        self.assertEqual(accessibility_problems(html), [])

    def test_banner_on_app_pages(self):
        self.client.post(reverse("demo:login"), {"role": "employee"})
        response = self.client.get(reverse("attendance:home"))
        html = response.content.decode()
        self.assertIn("demo-banner", html)
        self.assertIn("（ログイン中）", html)
        self.assertIn("clock-button--clock_in", html)
        self.assertEqual(accessibility_problems(html), [])

    # -- 区分のワンクリックログイン --------------------------------------------

    def test_role_login(self):
        response = self.client.post(reverse("demo:login"), {"role": "admin"})
        self.assertRedirects(response, reverse("management:home"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]),
                         get_user_model().objects.get(employee_number="40001").pk)

        response = self.client.post(reverse("demo:login"), {"role": "employee", "next": "/employee/monthly/"})
        self.assertRedirects(response, "/employee/monthly/", fetch_redirect_response=False)

    def test_role_login_rejects_unknown_role_and_external_next(self):
        response = self.client.post(reverse("demo:login"), {"role": "superuser"})
        self.assertRedirects(response, reverse("demo:guide"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post(reverse("demo:login"), {"role": "employee", "next": "https://example.com/"})
        self.assertRedirects(response, reverse("attendance:home"), fetch_redirect_response=False)

    def test_role_login_refuses_stopped_account(self):
        get_user_model().objects.filter(employee_number="10001").update(is_active=False)
        response = self.client.post(reverse("demo:login"), {"role": "employee"})
        self.assertRedirects(response, reverse("demo:guide"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_typed_login_with_demo_password(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": "10001", "password": DEMO_PASSWORD,
        })
        self.assertRedirects(response, reverse("attendance:home"), fetch_redirect_response=False)

    # -- 自動デモが前提とする画面の動作 -----------------------------------------

    def test_self_approval_is_blocked_and_second_admin_can_approve(self):
        own = CorrectionRequest.objects.get(employee__employee_number="40001", status="pending")
        url = f"{reverse('management:corrections')}?selected={own.pk}"
        self.client.post(reverse("demo:login"), {"role": "admin"})
        html = self.client.get(url).content.decode()
        self.assertIn("自分自身の申請は審査できません", html)
        self.assertNotIn('value="approve"', html)
        self.client.post(reverse("demo:login"), {"role": "admin2"})
        self.assertIn('value="approve"', self.client.get(url).content.decode())

    def test_revoking_second_admin_is_refused(self):
        admin2 = get_user_model().objects.get(employee_number="30001")
        self.client.post(reverse("demo:login"), {"role": "admin"})
        response = self.client.post(reverse("management:employee_role", args=[admin2.pk]), {
            "expected_role": "admin", "desired_role": "employee", "change_reason": "デモ",
        }, follow=True)
        self.assertContains(response, "有効な業務管理者は2人以上必要です")
        admin2.refresh_from_db()
        self.assertTrue(admin2.is_business_admin)

    def test_approve_pending_request(self):
        pending = CorrectionRequest.objects.get(employee__employee_number="10002", status="pending")
        self.client.post(reverse("demo:login"), {"role": "admin"})
        self.client.post(reverse("management:correction_review", args=[pending.pk]), {"action": "approve"})
        pending.refresh_from_db()
        self.assertEqual(pending.status, CorrectionRequest.Status.APPROVED)

    def test_employee_cannot_open_management(self):
        self.client.post(reverse("demo:login"), {"role": "employee"})
        response = self.client.get(reverse("management:attendance_list"))
        self.assertEqual(response.status_code, 403)

    # -- 初期化 ----------------------------------------------------------

    def test_reset_view_calls_reset_and_logs_out(self):
        self.client.post(reverse("demo:login"), {"role": "admin"})
        with mock.patch("demo.views.reset_demo_data") as reset, \
                mock.patch("demo.views.seconds_since_last_reset", return_value=None):
            response = self.client.post(reverse("demo:reset"))
        reset.assert_called_once()
        self.assertRedirects(response, reverse("demo:guide"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_reset_view_is_throttled(self):
        with mock.patch("demo.views.reset_demo_data") as reset, \
                mock.patch("demo.views.seconds_since_last_reset", return_value=1):
            self.client.post(reverse("demo:reset"))
        reset.assert_not_called()


@demo_settings()
class DemoDailyResetTests(TestCase):
    """日付が変わった最初のアクセスでの作り直し（demo/seed.py・demo/middleware.py）。"""

    def test_reset_if_new_day_does_not_deadlock(self):
        """作り直しの中で同じ鍵をもう一度取っても止まらない（Lock では止まっていた不具合の回帰テスト）。"""
        from . import seed

        def fake_reset(**kwargs):
            # 本物の reset_demo_data と同じく、同じ鍵を取得する
            acquired = seed._process_lock.acquire(timeout=2)
            self.assertTrue(acquired, "同じスレッドで鍵を取得できず、止まってしまう")
            seed._process_lock.release()

        with mock.patch.object(seed, "seeded_on", return_value=None), \
                mock.patch.object(seed, "reset_demo_data", side_effect=fake_reset) as reset:
            self.assertTrue(seed.reset_if_new_day())
        reset.assert_called_once()

    def test_reset_if_new_day_skips_when_already_seeded_today(self):
        from django.utils import timezone

        from . import seed

        with mock.patch.object(seed, "seeded_on", return_value=timezone.localdate()), \
                mock.patch.object(seed, "reset_demo_data") as reset:
            self.assertFalse(seed.reset_if_new_day())
        reset.assert_not_called()

    def test_middleware_checks_once_per_day_even_if_reset_fails(self):
        from .middleware import DemoDailyResetMiddleware

        middleware = DemoDailyResetMiddleware(lambda request: "ok")
        with override_settings(DEMO_DAILY_RESET=True), \
                mock.patch("demo.middleware.reset_if_new_day", side_effect=RuntimeError) as reset, \
                self.assertLogs("demo.middleware", level="ERROR") as logs:
            self.assertEqual(middleware(object()), "ok")
            self.assertEqual(middleware(object()), "ok")
        reset.assert_called_once()
        self.assertIn("デモデータを作り直せませんでした", logs.output[0])

    def test_middleware_does_nothing_outside_demo(self):
        from .middleware import DemoDailyResetMiddleware

        middleware = DemoDailyResetMiddleware(lambda request: "ok")
        with override_settings(DEMO_MODE=False, DEMO_DAILY_RESET=True), \
                mock.patch("demo.middleware.reset_if_new_day") as reset:
            middleware(object())
        reset.assert_not_called()


class DemoSystemCheckTests(TestCase):
    """デモ環境を公開ホストで動かさない確認（demo/checks.py）。"""

    def test_local_hosts_pass(self):
        from .checks import demo_is_local_only

        with override_settings(DEMO_MODE=True, ALLOWED_HOSTS=["127.0.0.1", "localhost"]):
            self.assertEqual(demo_is_local_only(None), [])

    def test_public_host_is_error(self):
        from .checks import demo_is_local_only

        with override_settings(DEMO_MODE=True, ALLOWED_HOSTS=["127.0.0.1", "demo.example.com"]):
            errors = demo_is_local_only(None)
        self.assertEqual([error.id for error in errors], ["demo.E001"])

    def test_not_checked_outside_demo(self):
        from .checks import demo_is_local_only

        with override_settings(DEMO_MODE=False, ALLOWED_HOSTS=["attendance.example.co.jp"]):
            self.assertEqual(demo_is_local_only(None), [])
