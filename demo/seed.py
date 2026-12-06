"""デモプレイ用データの作成と初期化。

今日の日付を基準に、架空の部署・社員と、前々月の1日から昨日までの勤怠を作る。
テストシナリオ（demo/scenarios.py）で試す状態がそろうように、次のデータも作る。

- 審査中の修正申請（承認・差戻しを試す。1件は業務管理者本人の申請で、自己承認の防止を確かめる）
- 差し戻された申請（一般社員が通知を確認し、再申請する）
- 退勤が記録されていない勤務（未完了の通知・管理画面の表示）
- 前々月は全員を月次確定済み、前月は一部だけ確定済み（残りを確定して CSV を出力する）
- 利用停止中の社員の打刻漏れ（業務管理者の代理申請）
- 今日、勤務中・休憩中の社員（管理画面の「今日の勤務状況」）

承認・差戻し・月次確定・未完了の通知は、画面と同じサービス関数で行う。
そのため操作履歴・通知・確定版の内容も、実際に操作した場合と同じ形で残る。
"""

import calendar
import random
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.db import connection, transaction
from django.utils import timezone

from attendance.incomplete import sync_incomplete_occurrences
from attendance.models import BreakInterval, ClockEvent, WorkSession
from auditlog.models import AuditLog
from corrections.services import submit_correction
from management.models import Department, DepartmentRegistration, EmployeeNumberHistory
from management.numbering_ledger import _file_lock, export_snapshot
from management.services import finalize_month, review_correction

from .accounts import DEMO_PASSWORD, DEPARTMENTS, PEOPLE, ROLES_BY_KEY


class DemoSeedError(Exception):
    """デモ環境以外での実行など、デモデータを作れない場合。"""


# ----------------------------------------------------------------------
# 実行環境の確認
# ----------------------------------------------------------------------


def ensure_demo_environment():
    """デモ環境の DB であることを確認する。開発用・本番用の DB を消さないため。"""
    if not getattr(settings, "DEMO_MODE", False):
        raise DemoSeedError(
            "デモ環境でのみ実行できます。--settings=config.settings_demo を指定してください。"
        )
    name = Path(str(connection.settings_dict["NAME"])).resolve()
    if name == (Path(settings.BASE_DIR) / "db.sqlite3").resolve():
        raise DemoSeedError("開発用の DB（db.sqlite3）はデモデータで上書きできません。")


def _state_dir():
    return Path(settings.DEMO_STATE_DIR)


def _marker_path():
    """最後にデモデータを作った日付を記録するファイル。"""
    return _state_dir() / "seeded-on.txt"


def seeded_on():
    """最後にデモデータを作った日付（未作成なら None）。"""
    try:
        return date.fromisoformat(_marker_path().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def seconds_since_last_reset():
    try:
        return timezone.now().timestamp() - _marker_path().stat().st_mtime
    except OSError:
        return None


# ----------------------------------------------------------------------
# 初期化（DB を空にして作り直す）
# ----------------------------------------------------------------------

# 同じプロセス内で初期化を重ねて実行しないための鍵。
# reset_if_new_day() が持ったまま reset_demo_data() を呼ぶため、同じスレッドが
# 重ねて取得できる RLock にする（Lock だと自分自身を待ち続けて止まる）。
# 別のプロセスとの排他は _file_lock（ファイルの鍵）で行う。
_process_lock = threading.RLock()


def reset_demo_data(*, now=None, migrate=False):
    """デモ用 DB を空にしてデモデータを作り直す。作成した件数の要約を返す。

    ログイン中のセッションも消えるため、操作中の利用者はログアウトされる。
    migrate=True なら DB の更新（manage.py migrate）も行う。False でも、表がなければ行う。
    """
    ensure_demo_environment()
    state_dir = _state_dir()
    state_dir.mkdir(parents=True, exist_ok=True)
    with _process_lock, _file_lock(state_dir / "reset"):
        if migrate or "accounts_employee" not in connection.introspection.table_names():
            call_command("migrate", interactive=False, verbosity=0)
        call_command("flush", interactive=False, verbosity=0)
        # 部署・番号の保全記録は、作り直した DB と組にする（古い記録が残ると採番が止まる）。
        Path(settings.NUMBERING_LEDGER_PATH).unlink(missing_ok=True)
        summary = build_demo_data(now=now)
        export_snapshot()
        _marker_path().write_text(summary.today.isoformat(), encoding="utf-8")
    return summary


def reset_if_new_day():
    """今日まだデモデータを作っていなければ作り直す（日付が変わった最初のアクセス用）。

    戻り値は作り直したかどうか。
    """
    today = timezone.localdate()
    if seeded_on() == today:
        return False
    ensure_demo_environment()
    _state_dir().mkdir(parents=True, exist_ok=True)
    with _process_lock:
        # 同時に来た別のリクエストが先に作り直していれば、何もしない。
        if seeded_on() == today:
            return False
        reset_demo_data()
    return True


# ----------------------------------------------------------------------
# データの作成
# ----------------------------------------------------------------------


@dataclass
class SeedSummary:
    today: date
    departments: int = 0
    employees: int = 0
    work_sessions: int = 0
    corrections: int = 0
    finalized_months: int = 0
    notes: list = field(default_factory=list)


def _previous_month(month_start):
    return (month_start - timedelta(days=1)).replace(day=1)


def recent_weekdays(today):
    """昨日以前の平日（新しい順）。シナリオで使う勤務日（d1, d2, …）を決める（demo/scenarios.py でも使う）。"""
    return [
        day for day in (today - timedelta(days=offset) for offset in range(1, 30))
        if day.weekday() < 5
    ]


def proxy_day(today):
    """利用停止中の社員（20003）の打刻漏れの日：前月の10日（土日なら次の平日）。"""
    day = _previous_month(today.replace(day=1)) + timedelta(days=9)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _last_day(month_start):
    return month_start.replace(day=calendar.monthrange(month_start.year, month_start.month)[1])


def _at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def _iso(value):
    return timezone.localtime(value).isoformat(timespec="seconds")


_password_hash = None


def _demo_password_hash():
    """デモ用パスワードのハッシュ。時間がかかるため、プロセスごとに1回だけ作って使い回す。"""
    global _password_hash
    if _password_hash is None:
        _password_hash = make_password(DEMO_PASSWORD)
    return _password_hash


class _Builder:
    def __init__(self, now):
        self.now = now.replace(microsecond=0)
        self.local_now = timezone.localtime(self.now)
        self.today = self.local_now.date()
        # 同じ日に作り直したときは同じ勤怠になるよう、日付から乱数を決める。
        self.random = random.Random(self.today.toordinal())
        self.this_month = self.today.replace(day=1)
        self.last_month = _previous_month(self.this_month)
        self.two_months_ago = _previous_month(self.last_month)
        self.hire_date = date(self.today.year - 2, 4, 1)
        self.retire_date = _last_day(self.last_month)
        self.recent = recent_weekdays(self.today)
        self.employees = {}
        self.departments = {}
        self.summary = SeedSummary(today=self.today)

    # -- 部署・社員 ------------------------------------------------------

    def create_departments(self):
        for code, name in DEPARTMENTS:
            self.departments[name] = Department.objects.create(name=name, code=code)
        self.summary.departments = len(self.departments)

    def create_employees(self):
        Employee = get_user_model()
        hashed = _demo_password_hash()
        for person in PEOPLE:
            employee = Employee(
                employee_number=person.number,
                last_name=person.last_name,
                first_name=person.first_name,
                is_business_admin=person.is_business_admin,
                is_active=person.active,
                password=hashed,
            )
            employee.department = person.department
            employee.hire_date = self.hire_date
            if not person.active:
                employee.retirement_date = self.retire_date
            employee.save()
            EmployeeNumberHistory.objects.create(
                department=self.departments[person.department],
                employee=employee,
                employee_number=person.number,
            )
            self.employees[person.number] = employee
        self.summary.employees = len(self.employees)

    def record_department_registrations(self):
        """部署の登録記録と操作履歴（画面から登録した場合と同じ形）。"""
        actor = self.employees[ROLES_BY_KEY["admin"].number]
        for department in self.departments.values():
            operation_id = uuid.uuid4()
            DepartmentRegistration.objects.create(
                department=department, actor=actor, operation_id=operation_id,
                name=department.name, code=department.code, is_active=department.is_active,
            )
            AuditLog.objects.create(
                actor=actor,
                action=AuditLog.Action.DEPARTMENT_CREATE,
                target_model=Department._meta.label,
                target_id=str(department.pk),
                before_data={},
                after_data={
                    "name": department.name, "code": department.code,
                    "is_active": department.is_active,
                },
                details={"operation_id": str(operation_id)},
            )

    # -- 勤怠 ----------------------------------------------------------

    def add_session(self, employee, day, clock_in, clock_out=None, breaks=(), open_break=None):
        """原打刻と有効値をそろえて1日分の勤務を作る（打刻画面で記録した場合と同じ形）。"""
        events = [(ClockEvent.Kind.CLOCK_IN, clock_in)]
        for start, end in breaks:
            events += [(ClockEvent.Kind.BREAK_START, start), (ClockEvent.Kind.BREAK_END, end)]
        if open_break is not None:
            events.append((ClockEvent.Kind.BREAK_START, open_break))
        if clock_out is not None:
            events.append((ClockEvent.Kind.CLOCK_OUT, clock_out))

        if clock_out is not None:
            status = WorkSession.Status.COMPLETED
        elif open_break is not None:
            status = WorkSession.Status.ON_BREAK
        else:
            status = WorkSession.Status.WORKING

        session = WorkSession.objects.create(
            employee=employee, work_date=day, clock_in_at=clock_in, clock_out_at=clock_out,
            status=status, version=len(events),
        )
        ClockEvent.objects.bulk_create([
            ClockEvent(
                work_session=session, kind=kind, recorded_at=recorded_at,
                operation_id=uuid.uuid4(), request_snapshot={},
            )
            for kind, recorded_at in events
        ])
        intervals = [BreakInterval(work_session=session, started_at=s, ended_at=e) for s, e in breaks]
        if open_break is not None:
            intervals.append(BreakInterval(work_session=session, started_at=open_break))
        BreakInterval.objects.bulk_create(intervals)
        if status != WorkSession.Status.COMPLETED:
            sync_incomplete_occurrences(session, now=self.now)
        self.summary.work_sessions += 1
        return session

    def usual_day(self, employee, day):
        """よくある1日（出勤 8:45〜9:20、昼休憩1時間、退勤 17:30〜20:00）の勤務（未保存）と打刻時刻。"""
        rng = self.random
        clock_in = _at(day, 8, 45) + timedelta(minutes=rng.randint(0, 35))
        lunch = _at(day, 12, 0) + timedelta(minutes=rng.choice([0, 0, 0, 5, 10, 15]))
        lunch_end = lunch + timedelta(hours=1)
        clock_out = _at(day, 17, 30) + timedelta(
            minutes=rng.choice([0, 5, 10, 20, 30, 30, 45, 60, 90, 120, 150])
        )
        session = WorkSession(
            employee=employee, work_date=day, clock_in_at=clock_in, clock_out_at=clock_out,
            status=WorkSession.Status.COMPLETED, version=4,
        )
        return session, (clock_in, lunch, lunch_end, clock_out)

    def save_usual_days(self, planned):
        """よくある1日の勤務をまとめて保存する（1件ずつ保存すると初期化に時間がかかるため）。"""
        sessions = WorkSession.objects.bulk_create([session for session, _ in planned])
        events, intervals = [], []
        kinds = (ClockEvent.Kind.CLOCK_IN, ClockEvent.Kind.BREAK_START,
                 ClockEvent.Kind.BREAK_END, ClockEvent.Kind.CLOCK_OUT)
        for session, (_, times) in zip(sessions, planned, strict=True):
            events += [
                ClockEvent(work_session=session, kind=kind, recorded_at=recorded_at,
                           operation_id=uuid.uuid4(), request_snapshot={})
                for kind, recorded_at in zip(kinds, times, strict=True)
            ]
            intervals.append(BreakInterval(work_session=session, started_at=times[1], ended_at=times[2]))
        ClockEvent.objects.bulk_create(events, batch_size=500)
        BreakInterval.objects.bulk_create(intervals, batch_size=500)
        self.summary.work_sessions += len(sessions)

    def special_days(self):
        """シナリオ用に、通常と違う勤務にする日（社員番号 → {勤務日: 作り方}）。"""
        d1, d2, d3, d4, d5, d6 = self.recent[:6]
        lunch = lambda day: [(_at(day, 12), _at(day, 13))]  # noqa: E731
        return {
            # 一般社員（デモの区分）：いつもどおりの日（修正申請のシナリオで使う）、
            # 休憩の打刻忘れ（承認済みの申請で修正）、打刻なし（差戻し済みの申請）
            "10001": {
                d1: lambda e, day: self.add_session(e, day, _at(day, 9), _at(day, 18), lunch(day)),
                d5: lambda e, day: self.add_session(e, day, _at(day, 9, 2), _at(day, 18, 10)),
                d3: None,
            },
            # 退勤時刻の修正を申請中
            "10002": {
                d2: lambda e, day: self.add_session(e, day, _at(day, 9), _at(day, 17, 30), lunch(day)),
            },
            # 昨日（直近の平日）の退勤が記録されていない
            "10003": {
                d1: lambda e, day: self.add_session(e, day, _at(day, 9, 5), None, lunch(day)),
            },
            # 外出で打刻できなかった日（申請中）
            "20001": {d4: None},
            # 業務管理者本人：出勤の打刻が遅れた日（申請中。本人は承認できない）
            "40001": {
                d6: lambda e, day: self.add_session(e, day, _at(day, 10, 30), _at(day, 18, 30), lunch(day)),
            },
            # 利用停止中の社員：打刻漏れの日（代理申請で登録する）
            "20003": {self.proxy_day: None},
        }

    @property
    def proxy_day(self):
        return proxy_day(self.today)

    def create_attendance(self):
        special = self.special_days()
        planned = []
        for person in PEOPLE:
            employee = self.employees[person.number]
            last = self.today - timedelta(days=1)
            if not person.active:
                last = min(last, self.retire_date)
            plan = special.get(person.number, {})
            day = self.two_months_ago
            while day <= last:
                if day in plan:
                    if plan[day] is not None:
                        plan[day](employee, day)
                elif day.weekday() < 5 and self.random.random() >= 0.04:
                    # 平日は約4%の確率で休み（記録なし）にする。
                    planned.append(self.usual_day(employee, day))
                day += timedelta(days=1)
        self.save_usual_days(planned)
        self.create_today()

    def create_today(self):
        """今日すでに出勤している社員（平日の10時以降に作り直した場合だけ）。"""
        if self.today.weekday() >= 5 or self.local_now.time() < time(10, 0):
            self.summary.notes.append("今日の勤務中・休憩中の社員は、平日10時以降の初期化で作成します。")
            return
        today = self.today
        self.add_session(self.employees["20002"], today, _at(today, 9, 3))
        self.add_session(
            self.employees["20001"], today, _at(today, 9, 12),
            open_break=self.now - timedelta(minutes=20),
        )

    # -- 修正申請・月次確定・通知（画面と同じサービス関数で行う） --------------

    def _session(self, number, day):
        return WorkSession.objects.filter(employee=self.employees[number], work_date=day).first()

    def _submit(self, number, day, clock_in, clock_out, breaks, reason, actor=None, **proxy):
        employee = self.employees[number]
        session = self._session(number, day)
        correction = submit_correction(
            employee_id=employee.pk,
            work_day=day,
            expected_version=session.version if session else 0,
            proposal={
                "clock_in_at": _iso(clock_in),
                "clock_out_at": _iso(clock_out),
                "breaks": [{"started_at": _iso(s), "ended_at": _iso(e)} for s, e in breaks],
            },
            reason=reason,
            actor_id=actor.pk if actor else None,
            **proxy,
        )
        self.summary.corrections += 1
        return correction

    def create_corrections(self):
        d1, d2, d3, d4, d5, d6 = self.recent[:6]
        admin = self.employees[ROLES_BY_KEY["admin"].number]
        admin2 = self.employees[ROLES_BY_KEY["admin2"].number]

        # 一般社員：休憩の追加を申請し、2人目の業務管理者が承認した
        approved = self._submit(
            "10001", d5, _at(d5, 9, 2), _at(d5, 18, 10), [(_at(d5, 12), _at(d5, 13))],
            "昼休憩の打刻を忘れたため、休憩時間（12:00〜13:00）を追加します。",
        )
        review_correction(manager_id=admin2.pk, correction_id=approved.pk, action="approve")

        # 一般社員：打刻なしの日の登録を申請したが、休憩がないため差し戻された
        returned = self._submit(
            "10001", d3, _at(d3, 9), _at(d3, 18), [],
            "出勤・退勤の打刻を忘れたため、勤務時間を登録します。",
        )
        review_correction(
            manager_id=admin.pk, correction_id=returned.pk, action="return",
            return_reason="休憩時間が入っていません。休憩（12:00〜13:00）を追加して、もう一度申請してください。",
        )

        # 審査中：退勤時刻の修正
        self._submit(
            "10002", d2, _at(d2, 9), _at(d2, 19), [(_at(d2, 12), _at(d2, 13))],
            "客先対応で19:00まで勤務しましたが、退勤の打刻を早く押してしまいました。",
        )
        # 審査中：打刻なしの日の登録
        self._submit(
            "20001", d4, _at(d4, 9), _at(d4, 18), [(_at(d4, 12), _at(d4, 13))],
            "終日外出（直行直帰）のため打刻できませんでした。",
        )
        # 審査中：業務管理者（1人目）本人の申請。本人は承認できず、2人目が承認する
        self._submit(
            "40001", d6, _at(d6, 9), _at(d6, 18, 30), [(_at(d6, 12), _at(d6, 13))],
            "出勤時に打刻を忘れ、10:30に打刻しました。実際の出勤は9:00です。",
        )

    def finalize_months(self):
        admin = self.employees[ROLES_BY_KEY["admin"].number]
        admin2 = self.employees[ROLES_BY_KEY["admin2"].number]
        # 前々月は全員確定済み。前月は2人だけ確定済みにし、残りを試せるようにする。
        targets = [(self.two_months_ago, person.number) for person in PEOPLE]
        targets += [(self.last_month, "20002"), (self.last_month, "30002")]
        for month, number in targets:
            employee = self.employees[number]
            manager = admin2 if employee.pk == admin.pk else admin
            finalize_month(
                manager_id=manager.pk, employee_id=employee.pk,
                target_month=month, checked_no_record=True,
            )
            self.summary.finalized_months += 1

    def notify_incomplete(self):
        call_command("notify_incomplete", stdout=StringIO())


@transaction.atomic
def build_demo_data(*, now=None):
    """空の DB にデモデータを作る（DB を空にする処理は reset_demo_data が行う）。"""
    builder = _Builder(now or timezone.now())
    builder.create_departments()
    builder.create_employees()
    builder.record_department_registrations()
    builder.create_attendance()
    builder.create_corrections()
    builder.finalize_months()
    builder.notify_incomplete()
    return builder.summary
