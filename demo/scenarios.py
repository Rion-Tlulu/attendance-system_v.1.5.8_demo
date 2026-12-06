"""デモプレイのテストシナリオ（区分ごと）と、自動再生の手順。

各シナリオは次の内容を持つ。

- steps：自分で操作するときの手順（画面に表示する）
- check：確認ポイント（期待する結果）
- autoplay：自動再生の手順（static/js/demo.js が実行する。None なら自動再生なし）

自動再生の手順（1件 = 1つの dict）
    {"do": "login", "role": 区分のキー, "next": 開く画面}   ワンクリックログイン
    {"do": "logout"}                                        ログアウト
    {"do": "go", "url": URL}                                 画面を開く
    {"do": "say", "target": CSS, "say": 説明}                対象を強調して説明する
    {"do": "type", "target": CSS, "value": 文字, "say": 説明} 1文字ずつ入力する
    {"do": "fill", "target": CSS, "value": 値, "say": 説明}   日付・時刻・選択肢をまとめて入力する
    {"do": "check", "target": CSS, "say": 説明}              チェックボックス・ラジオボタンを選ぶ
    {"do": "click", "target": CSS, "say": 説明, "navigates": True/False}
                    navigates：押すと画面を読み直す（POST の送信など）
    {"do": "waitFor", "target": CSS}                         対象が表示されるまで待つ
    {"do": "remember", "target": CSS, "as": 名前}            表示された値を覚える（value・type で「{{名前}}」と書いて使う）
共通の指定
    "path"：この画面（URL の先頭）で実行する。画面が切り替わるまで待つ。
    "query"：URL の検索条件（?以降）にこの文字が含まれるまで待つ。
    "text"：対象（または対象を含む行・カード）に含まれる文字で絞り込む。
    "exact"：True なら、text を対象そのものの文字だけで比べる。
    "optional"：True なら、対象が見つからないときは飛ばして次へ進む。

自動再生はデモデータの初期状態（demo/seed.py）を前提にしている。
- 前提のデータ（審査中の申請など）がもうない場合は "missing" に理由を入れる。そのシナリオは
  「初期化して自動で動かす」になり、データを初期化してから再生する（needsReset）。
- それ以外の理由で途中で止まったときは、画面の「初期化してもう一度再生」で戻して最初からやり直せる。
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from corrections.models import CorrectionRequest

from .accounts import ROLES_BY_KEY
from .seed import proxy_day, recent_weekdays

LOGIN = "/accounts/login/"
PASSWORD_CHANGE = "/accounts/password/change/"
EMPLOYEES = "/management/employees/"
FLASH = ".flash-messages .alert"

# 「すべて続けて再生」の順番。データを変えるシナリオが、ほかのシナリオの前提を崩さない順にしている
# （例：前月の月次確定は、同じ月に審査中の申請ができる前に行う）。
PLAYLIST = [
    "employee-login", "employee-clock", "employee-break_leave", "employee-monthly",
    "admin-dashboard", "admin-approve", "admin-reject", "admin-finalize", "admin-reopen",
    "admin-bulk_export",
    "employee-correction", "employee-returned",
    "admin-proxy", "admin-employee_create", "admin-department", "admin-deactivate", "admin-audit",
    "rules-self_approval", "rules-self_finalize", "rules-two_admins", "rules-finalized_locked",
    "rules-forbidden",
]


def _employee_pk(number):
    return get_user_model().objects.filter(employee_number=number).values_list("pk", flat=True).first()


def _correction_pk(number, status):
    return (
        CorrectionRequest.objects.filter(employee__employee_number=number, status=status)
        .order_by("-created_at").values_list("pk", flat=True).first()
    )


def _month_url(pk, month):
    if not pk:
        return None
    return reverse("management:employee_month", args=[pk, month.year, month.month])


def _label(day):
    return f"{day.month}月{day.day}日"


def _at(day, hhmm):
    """datetime-local の入力欄に入れる値（例：2026-12-04T19:30）。"""
    return f"{day:%Y-%m-%d}T{hhmm}"


def _clock_steps(button, say, result):
    """打刻ボタンを押して、自動ログアウト後の結果表示を確認する手順。"""
    home = reverse("attendance:home")
    return [
        {"do": "login", "role": "employee", "next": home},
        {"do": "click", "path": home, "target": f".clock-button--{button}", "say": say, "navigates": True},
        {"do": "say", "path": LOGIN, "target": "[data-clock-result]", "say": result},
    ]


def build_categories():
    """区分ごとのシナリオ一覧（画面表示と自動再生の両方に使う）。"""
    today = timezone.localdate()
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    two_months_ago = (last_month - timedelta(days=1)).replace(day=1)
    last_month_label = f"{last_month.year}年{last_month.month}月"
    two_months_label = f"{two_months_ago.year}年{two_months_ago.month}月"
    recent = recent_weekdays(today)
    d1, d3 = recent[0], recent[2]
    pday = proxy_day(today)
    locked_day = two_months_ago + timedelta(days=14)
    while locked_day.weekday() >= 5:
        locked_day += timedelta(days=1)

    employee_pk = _employee_pk(ROLES_BY_KEY["employee"].number)
    admin_pk = _employee_pk(ROLES_BY_KEY["admin"].number)
    admin2_pk = _employee_pk(ROLES_BY_KEY["admin2"].number)
    suzuki_pk = _employee_pk("10002")
    retired_pk = _employee_pk("20003")
    nakamura_pk = _employee_pk("30002")
    pending_pk = _correction_pk("10002", CorrectionRequest.Status.PENDING)
    ito_pending_pk = _correction_pk("20001", CorrectionRequest.Status.PENDING)
    own_pending_pk = _correction_pk(ROLES_BY_KEY["admin"].number, CorrectionRequest.Status.PENDING)
    returned_pk = _correction_pk(ROLES_BY_KEY["employee"].number, CorrectionRequest.Status.RETURNED)

    home = reverse("attendance:home")
    monthly = reverse("attendance:monthly")
    corrections = reverse("corrections:list")
    management = "/management/"
    queue = reverse("management:corrections")
    exports = reverse("management:bulk_export")
    audit = reverse("management:audit_history")
    department_new = reverse("management:department_create")
    employee_new = reverse("management:employee_create")
    d1_daily = reverse("attendance:daily", args=[d1.year, d1.month, d1.day])
    locked_daily = reverse("attendance:daily", args=[locked_day.year, locked_day.month, locked_day.day])

    month_url = _month_url(employee_pk, last_month)
    reopen_url = _month_url(suzuki_pk, two_months_ago)
    own_month_url = _month_url(admin_pk, last_month)
    proxy_month_url = _month_url(retired_pk, last_month)
    role_url = reverse("management:employee_role", args=[admin2_pk]) if admin2_pk else None
    status_url = reverse("management:employee_status", args=[nakamura_pk]) if nakamura_pk else None

    # ------------------------------------------------------------------
    # 一般社員の機能
    # ------------------------------------------------------------------
    employee = [
        {
            "key": "login",
            "title": "ログイン画面の動作を見る",
            "summary": "社員番号とパスワードでログインします。誤ったパスワードでは、画面を移動せずにエラーを表示します。",
            "steps": [
                "ログアウトしてログイン画面を開く",
                "社員番号 10001 と誤ったパスワードを入力して「ログイン」を押す",
                "正しいパスワードを入力し、「表示する」で入力内容を確かめてからログインする",
            ],
            "check": "誤ったパスワードではエラーが表示され、正しいパスワードでは打刻ホームが開くこと。",
            "autoplay": [
                {"do": "logout"},
                {"do": "say", "path": LOGIN, "target": "[data-login-form]",
                 "say": "ログイン画面です。社員番号とパスワードでログインします。"},
                {"do": "type", "path": LOGIN, "target": "[data-login-form] input[name=username]",
                 "value": "10001", "say": "社員番号を入力します。"},
                {"do": "type", "path": LOGIN, "target": "[data-login-form] input[name=password]",
                 "value": "wrong-pass", "say": "わざと誤ったパスワードを入力してみます。"},
                {"do": "click", "path": LOGIN, "target": "[data-login-form] button[type=submit]",
                 "say": "「ログイン」を押します。"},
                {"do": "say", "path": LOGIN, "target": "#login-form-errors:not([hidden])",
                 "say": "画面を移動せずにエラーを表示します。アカウントの有無は分からない共通の案内です。"},
                {"do": "type", "path": LOGIN, "target": "[data-login-form] input[name=password]",
                 "value": "DemoPlay2026", "say": "正しいパスワードを入力し直します。"},
                {"do": "click", "path": LOGIN, "target": "[data-toggle-password]",
                 "say": "「表示する」で、入力したパスワードを確認できます。"},
                {"do": "click", "path": LOGIN, "target": "[data-toggle-password]",
                 "say": "確認できたら、もう一度押して隠します。"},
                {"do": "click", "path": LOGIN, "target": "[data-login-form] button[type=submit]",
                 "say": "ログインします。", "navigates": True},
                {"do": "say", "path": home, "target": "main h1",
                 "say": "ログインすると打刻ホームが開きます。勤務状態に合ったボタンだけが表示されます。"},
            ],
        },
        {
            "key": "clock",
            "title": "出勤を打刻する",
            "summary": "打刻ボタンを押すと時刻を記録し、共用端末での使い回しを防ぐため自動でログアウトします。",
            "steps": [
                "一般社員でログインする",
                "打刻ホームで「出勤」を押す",
                "もう一度ログインし、ボタンが「休憩開始」「退勤」に変わったことを確かめる",
            ],
            "check": "「出勤を記録しました HH:MM。ログアウトしました」と表示され、再ログイン後は休憩開始・退勤のボタンになること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": home},
                {"do": "say", "path": home, "target": "main h1",
                 "say": "一般社員（山田 太郎）の打刻ホームです。まだ今日は出勤していません。"},
                {"do": "click", "path": home, "target": ".clock-button--clock_in",
                 "say": "「出勤」を押します。時刻はサーバーの時計で記録します。", "navigates": True},
                {"do": "say", "path": LOGIN, "target": "[data-clock-result]",
                 "say": "記録した時刻を表示して、自動でログアウトしました。"},
                {"do": "login", "role": "employee", "next": home},
                {"do": "say", "path": home, "target": ".clock-button--break_start",
                 "say": "もう一度ログインすると、ボタンが「休憩開始」「退勤」に変わっています。"},
            ],
        },
        {
            "key": "break_leave",
            "title": "休憩と退勤を打刻する",
            "summary": "休憩開始・休憩終了・退勤を順に打刻し、1日の勤務を記録します。打刻のたびに自動でログアウトします。",
            "steps": [
                "一般社員でログインし、出勤していなければ「出勤」を押す",
                "もう一度ログインして「休憩開始」、次に「休憩終了」を押す",
                "最後に「退勤」を押し、「自分の勤怠」で今日の勤務が記録されたことを確かめる",
            ],
            "check": "打刻のたびにボタンが勤務状態に合わせて変わり、今日の勤務・休憩時間が記録されること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": home},
                {"do": "click", "path": home, "target": ".clock-button--clock_in", "optional": True,
                 "say": "まだ出勤していないので、先に「出勤」を押します。", "navigates": True},
                *_clock_steps("break_start", "「休憩開始」を押します。",
                              "休憩の開始を記録して、自動でログアウトしました。"),
                *_clock_steps("break_end", "休憩から戻ったら「休憩終了」を押します。",
                              "休憩の終了を記録しました。"),
                *_clock_steps("clock_out", "仕事が終わったら「退勤」を押します。",
                              "退勤を記録しました。今日の勤務はこれで完了です。"),
                {"do": "login", "role": "employee", "next": monthly},
                {"do": "say", "path": monthly, "target": f"#day-{today:%Y-%m-%d}",
                 "say": "「自分の勤怠」に、今日の出勤・休憩・退勤と勤務時間が記録されています。"},
            ],
        },
        {
            "key": "monthly",
            "title": "自分の勤怠とグラフを見る",
            "summary": "月ごとの勤務時間・休憩時間の一覧と、グラフを確認します。",
            "steps": [
                "一般社員でログインし、左メニューの「自分の勤怠」を開く",
                "「前月」で表示する月を切り替える",
                "「グラフを表示」で勤務時間のグラフを開く",
            ],
            "check": "日ごとの出勤・退勤・休憩・勤務時間と、月の合計が表示されること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": monthly},
                {"do": "say", "path": monthly, "target": "main h1",
                 "say": "自分の勤怠です。1日から月末までの勤務を一覧で確認できます。"},
                {"do": "say", "path": monthly, "target": "#e02-records-title",
                 "say": "日ごとの出勤・退勤・休憩・勤務時間です。「詳細」から日別の打刻履歴も見られます。"},
                {"do": "click", "path": monthly, "target": "main a.btn", "text": "前月", "exact": True,
                 "say": "「前月」で、先月の勤怠に切り替えます。"},
                {"do": "say", "path": monthly, "query": f"month={last_month:%Y-%m}", "target": "main h1",
                 "say": f"{last_month_label}の勤怠が表示されました。"},
                {"do": "click", "path": monthly, "target": "a[data-open-details]",
                 "say": "「グラフを表示」を押します。"},
                {"do": "say", "path": monthly, "target": "#e02-chart",
                 "say": "勤務時間をグラフで確認できます。色だけに頼らず、数値でも読めるようにしています。"},
            ],
        },
        {
            "key": "correction",
            "title": "打刻の修正を申請する",
            "summary": "打刻を押し間違えた日の修正を申請します。承認されるまで、元の打刻は変わりません。",
            "steps": [
                f"一般社員でログインし、「自分の勤怠」で{_label(d1)}の「詳細」を開く",
                "「修正を申請する」を押し、退勤の操作で「変更」を選んで正しい時刻を入力する",
                "修正理由を入力して「内容を確認」→「申請する」を押す",
            ],
            "check": "確認画面で変更前と変更後を確かめてから申請でき、申請履歴に「審査中」で表示されること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": d1_daily},
                {"do": "say", "path": d1_daily, "target": "main h1",
                 "say": f"{_label(d1)}の日別詳細です。退勤は18:00で記録されていますが、実際は19:30まで働いていました。"},
                {"do": "click", "path": d1_daily, "target": "main a.btn-primary", "text": "修正を申請する",
                 "exact": True, "say": "「修正を申請する」を押します。"},
                {"do": "check", "path": "/employee/corrections/new/", "target": "input[name=clock_out_op][value=change]",
                 "say": "退勤の操作で「変更」を選ぶと、変更後の時刻を入力できます。"},
                {"do": "fill", "path": "/employee/corrections/new/", "target": "#id_clock_out_at",
                 "value": _at(d1, "19:30"), "say": "正しい退勤時刻（19:30）を入力します。"},
                {"do": "type", "path": "/employee/corrections/new/", "target": "#id_reason",
                 "value": "会議が長引き、退勤の打刻を早く押してしまいました。", "say": "修正理由を入力します。"},
                {"do": "click", "path": "/employee/corrections/new/", "target": "main form button[type=submit]",
                 "text": "内容を確認", "exact": True, "say": "「内容を確認」を押します。", "navigates": True},
                {"do": "say", "path": "/employee/corrections/new/", "target": "main h1", "text": "確認", "exact": True,
                 "say": "確認画面です。変更前と変更後を並べて表示します。まだ申請は完了していません。"},
                {"do": "click", "path": "/employee/corrections/new/", "target": "main form button[type=submit]",
                 "text": "申請する", "exact": True, "say": "「申請する」を押します。", "navigates": True},
                {"do": "say", "target": FLASH,
                 "say": "申請しました。管理者が承認すると勤怠に反映され、通知が届きます。"},
            ],
            "missing": None if employee_pk else "山田さんのデータがありません。",
        },
        {
            "key": "returned",
            "title": "差し戻された申請を確認して再申請する",
            "summary": "管理者に差し戻された修正申請を、通知から確認して再申請します。",
            "steps": [
                "一般社員でログインし、ヘッダーの「通知」を開く",
                "「申請履歴」で差戻しの申請を開き、差戻し理由を確認する",
                "「再申請する」を押し、休憩を追加して申請する",
            ],
            "check": "差戻し理由が表示され、再申請すると申請履歴が「審査中」になること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": corrections},
                {"do": "click", "path": corrections, "target": "#notification-panel-open",
                 "say": "まずヘッダーの「通知」を開きます。"},
                {"do": "say", "target": "#notification-panel:not([hidden])",
                 "say": "申請の承認・差戻しなどの通知が届いています。"},
                {"do": "click", "target": "#notification-panel-close", "say": "通知を閉じます。"},
                {"do": "click", "path": corrections, "target": "main a[href*='/employee/corrections/']",
                 "text": "差戻し", "say": "申請履歴から、差し戻された申請を開きます。"},
                {"do": "say", "path": "/employee/corrections/", "target": ".alert-warning", "text": "差戻し理由",
                 "say": "管理者が入力した差戻し理由です。休憩が入っていなかったようです。"},
                {"do": "click", "path": "/employee/corrections/", "target": "main a.btn-primary",
                 "text": "再申請", "say": "「再申請する」を押します。"},
                {"do": "check", "path": "/employee/corrections/new/", "target": "input[name=clock_in_op][value=add]",
                 "say": f"{_label(d3)}は打刻がないため、出勤を「追加」します。"},
                {"do": "fill", "path": "/employee/corrections/new/", "target": "#id_clock_in_at",
                 "value": _at(d3, "09:00"), "say": "出勤 9:00 を入力します。"},
                {"do": "check", "path": "/employee/corrections/new/", "target": "input[name=clock_out_op][value=add]",
                 "say": "退勤も「追加」します。"},
                {"do": "fill", "path": "/employee/corrections/new/", "target": "#id_clock_out_at",
                 "value": _at(d3, "18:00"), "say": "退勤 18:00 を入力します。"},
                {"do": "click", "path": "/employee/corrections/new/", "target": "[data-e03-add-break]",
                 "say": "差戻し理由のとおり、「休憩を追加」を押します。"},
                {"do": "fill", "path": "/employee/corrections/new/", "target": "[name='breaks-0-started_at']",
                 "value": _at(d3, "12:00"), "say": "休憩の開始 12:00 を入力します。"},
                {"do": "fill", "path": "/employee/corrections/new/", "target": "[name='breaks-0-ended_at']",
                 "value": _at(d3, "13:00"), "say": "休憩の終了 13:00 を入力します。"},
                {"do": "type", "path": "/employee/corrections/new/", "target": "#id_reason",
                 "value": "休憩（12:00〜13:00）を追加しました。", "say": "修正理由を入力します。"},
                {"do": "click", "path": "/employee/corrections/new/", "target": "main form button[type=submit]",
                 "text": "内容を確認", "exact": True, "say": "「内容を確認」を押します。", "navigates": True},
                {"do": "say", "path": "/employee/corrections/new/", "target": "main h1", "text": "確認", "exact": True,
                 "say": "追加した出勤・退勤・休憩を確認します。"},
                {"do": "click", "path": "/employee/corrections/new/", "target": "main form button[type=submit]",
                 "text": "申請する", "exact": True, "say": "「申請する」を押します。", "navigates": True},
                {"do": "say", "target": FLASH, "say": "再申請しました。もう一度、管理者の審査を待ちます。"},
            ],
            "missing": None if returned_pk else "山田さんの差し戻された申請がありません。",
        },
    ]

    # ------------------------------------------------------------------
    # 業務管理者の機能
    # ------------------------------------------------------------------
    admin = [
        {
            "key": "dashboard",
            "title": "全社員の勤怠状況を見る",
            "summary": "管理者画面の勤怠一覧で、申請待ち・未完了勤務の件数と全社員の状況を確認します。",
            "steps": [
                "業務管理者でログインし、ヘッダーの「管理者画面へ」を押す",
                "「申請待ち」「未完了勤務」の件数を確認する",
                "「対象者を確認」で、退勤が記録されていない社員を絞り込む",
            ],
            "check": "申請待ち・未完了勤務の件数と、社員ごとの勤務状態が表示されること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": management},
                {"do": "say", "path": management, "target": "main h1",
                 "say": "業務管理者（佐藤 美咲）の管理者画面です。全社員の勤怠を確認できます。"},
                {"do": "say", "path": management, "target": ".stat-cards",
                 "say": "確認が必要な「申請待ち」と「未完了勤務」の件数を、最初に表示します。"},
                {"do": "click", "path": management, "target": ".stat-card a", "text": "未完了勤務",
                 "say": "「対象者を確認」で、退勤が記録されていない社員を絞り込みます。"},
                {"do": "say", "path": management, "query": "status=incomplete", "target": "main section.card",
                 "say": "田中 翔太さんの退勤が記録されていません。本人と管理者には通知も届いています。"},
            ],
        },
        {
            "key": "approve",
            "title": "修正申請を承認する",
            "summary": "社員から届いた修正申請を、修正前後の差分を見て承認します。承認すると勤怠に反映され、本人に通知します。",
            "steps": [
                "業務管理者でログインし、左メニューの「申請一覧と詳細」を開く",
                "鈴木 花子さん（10002）の申請を選び、修正前と修正案の差分を確認する",
                "「承認する」を押す",
            ],
            "check": "申請が「承認済み」になり、鈴木さんの勤怠の退勤時刻が19:00に変わること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": queue},
                {"do": "say", "path": queue, "target": "#request-list-title",
                 "say": "審査中の修正申請の一覧です。"},
                {"do": "click", "path": queue, "target": "a.request-item", "text": "10002",
                 "say": "鈴木 花子さんの申請を選びます。"},
                {"do": "waitFor", "path": queue, "target": "a.request-item--current", "text": "10002"},
                {"do": "say", "path": queue, "target": ".review-card table, .review-card .diff-table, .review-card",
                 "say": "修正前の値と申請内容（修正案）を並べて表示します。退勤を17:30から19:00に直す申請です。"},
                {"do": "say", "path": queue, "target": ".reason-box", "say": "申請理由も確認します。"},
                {"do": "click", "path": queue, "target": "button[name=action][value=approve]",
                 "say": "「承認する」を押します。", "navigates": True},
                {"do": "say", "path": management, "target": FLASH,
                 "say": "承認しました。勤怠に反映され、本人へ通知が届きます。操作履歴にも記録されます。"},
            ],
            "missing": None if pending_pk else "鈴木さんの審査中の申請がありません。",
        },
        {
            "key": "reject",
            "title": "修正申請を差し戻す",
            "summary": "内容に不足がある申請は、理由を書いて差し戻します。社員は理由を見て申請し直せます。",
            "steps": [
                "業務管理者でログインし、「申請一覧と詳細」で伊藤 さくらさん（20001）の申請を選ぶ",
                "差戻し理由を入力する",
                "「差戻す」を押す",
            ],
            "check": "申請が「差戻し」になり、差戻し理由が本人の申請詳細に表示されること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": queue},
                {"do": "click", "path": queue, "target": "a.request-item", "text": "20001",
                 "say": "伊藤 さくらさんの申請を選びます。外出で打刻できなかった日の申請です。"},
                {"do": "waitFor", "path": queue, "target": "a.request-item--current", "text": "20001"},
                {"do": "say", "path": queue, "target": ".reason-box",
                 "say": "申請理由を確認します。外出先と時刻の根拠が書かれていません。"},
                {"do": "type", "path": queue, "target": "#return-reason",
                 "value": "外出先と時刻が分かるように、理由を書き足して申請し直してください。",
                 "say": "差戻し理由を入力します。社員の申請詳細と通知に表示されます。"},
                {"do": "click", "path": queue, "target": "button[name=action][value=return]",
                 "say": "「差戻す」を押します。", "navigates": True},
                {"do": "say", "target": FLASH,
                 "say": "差し戻しました。本人に通知が届き、理由を見て申請し直せます。"},
            ],
            "missing": None if ito_pending_pk else "伊藤さんの審査中の申請がありません。",
        },
        {
            "key": "finalize",
            "title": "前月の勤怠を月次確定してCSVを作る",
            "summary": f"{last_month_label}の勤怠を照合して確定し、CSV の出力IDを作ります。確定した月は打刻・申請で変更できなくなります。",
            "steps": [
                "業務管理者でログインし、左メニューの「月次詳細と出力」を開く",
                f"社員「山田 太郎」、対象月「{last_month_label}」を選んで表示する",
                "照合のチェックを入れて「月次確定する」を押し、「CSVの出力IDを作成」を押す",
            ],
            "check": "状態が「確定済み」になり、CSV をダウンロードできること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": month_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": f"山田 太郎さんの{last_month_label}の月次詳細です。"},
                {"do": "check", "path": EMPLOYEES, "target": "input[name=checked_no_record]",
                 "say": "別に管理している資料と照合したことを確認して、チェックを入れます。"},
                {"do": "click", "path": EMPLOYEES, "target": "form[action$='/finalize/'] button[type=submit]",
                 "say": "「月次確定する」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": FLASH,
                 "say": "確定しました。確定した時点の内容を保存し、本人へ通知します。"},
                {"do": "click", "path": EMPLOYEES, "target": "form[action$='/csv/'] button",
                 "say": "「CSVの出力IDを作成」を押します。確定した内容から CSV を作ります。", "navigates": True},
                {"do": "say", "path": "/management/exports/", "target": "main h1",
                 "say": "出力IDを作りました。同じ出力IDからは、何度ダウンロードしても同じ内容の CSV を取得できます。"},
                {"do": "say", "path": "/management/exports/", "target": "main a[href*='/management/exports/']",
                 "say": "ここから CSV をダウンロードできます（Excel で開いても文字化けしない形式です）。"},
            ],
            "missing": None if month_url else "山田さんのデータがありません。",
        },
        {
            "key": "reopen",
            "title": "月次確定を解除する",
            "summary": "確定後に修正が必要になった月は、理由を記録して確定を解除します。解除すると、その確定版の CSV は使えなくなります。",
            "steps": [
                f"業務管理者でログインし、「月次詳細と出力」で鈴木 花子さんの{two_months_label}を開く",
                "解除の理由を入力する",
                "「解除する」を押す",
            ],
            "check": "状態が「未確定」に戻り、解除の理由が操作履歴に残ること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": reopen_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": f"鈴木 花子さんの{two_months_label}の月次詳細です。この月は確定済みです。"},
                {"do": "say", "path": EMPLOYEES, "target": "main .alert-success", "text": "解除すると",
                 "say": "解除すると、この確定版の CSV は取得できなくなることを案内します。"},
                {"do": "type", "path": EMPLOYEES, "target": "#reopen-reason",
                 "value": "本人から打刻の修正依頼があったため、確定を解除します。",
                 "say": "解除の理由を入力します（必須）。"},
                {"do": "click", "path": EMPLOYEES, "target": "form[action$='/reopen/'] button[type=submit]",
                 "say": "「解除する」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": FLASH,
                 "say": "確定を解除しました。修正申請を処理したあと、もう一度確定できます。"},
            ],
            "missing": None if reopen_url else "鈴木さんのデータがありません。",
        },
        {
            "key": "bulk_export",
            "title": "部署ごとにCSVをまとめて出力する",
            "summary": "月と対象（全社員・部署・社員）を選び、確定済みの勤怠をまとめて CSV に出力します。",
            "steps": [
                "業務管理者でログインし、左メニューの「CSV出力」を開く",
                f"対象月「{two_months_label}」、対象「部署」で「営業部」を選び、「対象を確認する」を押す",
                "対象を確認して「出力IDを作成する」を押す",
            ],
            "check": "対象の社員と確定状況が表示され、出力IDから CSV をダウンロードできること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": exports},
                {"do": "say", "path": exports, "target": "main h1",
                 "say": "CSV出力です。確定済みの勤怠を、全社員・部署・社員の単位でまとめて出力できます。"},
                {"do": "fill", "path": exports, "target": "#id_month", "value": f"{two_months_ago:%Y-%m}",
                 "say": f"対象月に{two_months_label}を選びます。"},
                {"do": "check", "path": exports, "target": "#id_scope_1", "say": "対象を「部署」にします。"},
                {"do": "fill", "path": exports, "target": "#id_department", "value": "営業部",
                 "say": "「営業部」を選びます。"},
                {"do": "click", "path": exports, "target": "button[name=mode][value=preview]",
                 "say": "「対象を確認する」を押します。", "navigates": True},
                {"do": "say", "path": exports, "target": "button[name=mode][value=create]",
                 "say": "対象の社員と確定状況を確認できたら、出力IDを作成します。"},
                {"do": "click", "path": exports, "target": "button[name=mode][value=create]",
                 "say": "「出力IDを作成する」を押します。", "navigates": True},
                {"do": "say", "path": "/management/exports/", "target": "main h1",
                 "say": "出力IDを作りました。ここから CSV をダウンロードできます。"},
            ],
        },
        {
            "key": "employee_create",
            "title": "社員を登録する（社員番号の自動採番）",
            "summary": "部署を選ぶと、部署コードから社員番号を自動で採番し、初期パスワードを発行します。",
            "steps": [
                "業務管理者でログインし、「社員管理」から「社員登録」を開く",
                "氏名・部署・入社日を入力して確認し、登録する",
                "表示された社員番号と初期パスワードでログインし、パスワード変更を求められることを確かめる",
            ],
            "check": "部署コードで始まる5桁の社員番号が発行され、初回ログイン時にパスワード変更画面が開くこと。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": employee_new},
                {"do": "say", "path": employee_new, "target": "main h1",
                 "say": "社員登録です。新しく入社した社員を登録します。"},
                {"do": "type", "path": employee_new, "target": "#id_last_name", "value": "木村", "say": "姓を入力します。"},
                {"do": "type", "path": employee_new, "target": "#id_first_name", "value": "結衣", "say": "名を入力します。"},
                {"do": "fill", "path": employee_new, "target": "#id_department_choice", "value": "1",
                 "say": "部署に「開発部（コード1）」を選びます。"},
                {"do": "say", "path": employee_new, "target": "#employee-number-candidate", "text": "1", "exact": True,
                 "say": "部署コード「1」から始まる社員番号の候補を、自動で表示します。"},
                {"do": "fill", "path": employee_new, "target": "#id_hire_date", "value": f"{today:%Y-%m-%d}",
                 "say": "入社日を入力します。"},
                {"do": "click", "path": employee_new, "target": "button[name=preview]",
                 "say": "「登録する」を押して、内容を確認します。", "navigates": True},
                {"do": "say", "path": employee_new, "target": "main h1", "text": "確認", "exact": True,
                 "say": "登録内容の確認画面です。"},
                {"do": "click", "path": employee_new, "target": "[data-credential-issue-submit]",
                 "say": "「社員を登録する」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": "section[aria-labelledby=issued-person]",
                 "say": "社員番号を発行しました。一度発行した番号は、ほかの人に再利用しません。"},
                {"do": "remember", "path": EMPLOYEES, "target": "section[aria-labelledby=issued-person] dd", "as": "number"},
                {"do": "remember", "path": EMPLOYEES, "target": "#issued-password", "as": "password"},
                {"do": "click", "path": EMPLOYEES, "target": "[data-issued-toggle]",
                 "say": "初期パスワード（72時間有効）です。本人に個別に渡します。"},
                {"do": "logout"},
                {"do": "type", "path": LOGIN, "target": "[data-login-form] input[name=username]",
                 "value": "{{number}}", "say": "新しい社員として、発行された社員番号でログインしてみます。"},
                {"do": "type", "path": LOGIN, "target": "[data-login-form] input[name=password]",
                 "value": "{{password}}", "say": "初期パスワードを入力します。"},
                {"do": "click", "path": LOGIN, "target": "[data-login-form] button[type=submit]",
                 "say": "ログインします。", "navigates": True},
                {"do": "say", "path": PASSWORD_CHANGE, "target": "main h1",
                 "say": "初回は、パスワードを変更するまでほかの画面を開けません。"},
                {"do": "type", "path": PASSWORD_CHANGE, "target": "input[name=old_password]",
                 "value": "{{password}}", "say": "現在の（初期）パスワードを入力します。"},
                {"do": "type", "path": PASSWORD_CHANGE, "target": "input[name=new_password1]",
                 "value": "Spring2026Start", "say": "新しいパスワードを入力します（8〜16文字）。"},
                {"do": "type", "path": PASSWORD_CHANGE, "target": "input[name=new_password2]",
                 "value": "Spring2026Start", "say": "確認のため、もう一度入力します。"},
                {"do": "click", "path": PASSWORD_CHANGE, "target": "main form button[type=submit]",
                 "say": "「変更する」を押します。", "navigates": True},
                {"do": "say", "path": home, "target": "main h1",
                 "say": "パスワードを変更すると、打刻ホームが使えるようになります。"},
            ],
        },
        {
            "key": "department",
            "title": "部署を登録する",
            "summary": "新しい部署を登録します。部署コード（社員番号の先頭1桁）は、まだ使っていない番号から選びます。",
            "steps": [
                "業務管理者でログインし、左メニューの「部署登録」を開く",
                "部署名を入力し、部署コードを確認する",
                "「部署を登録」→「部署を登録する」を押す",
            ],
            "check": "部署が登録され、社員登録の部署の選択肢に表示されること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": department_new},
                {"do": "say", "path": department_new, "target": "main h1",
                 "say": "部署登録です。部署コードは社員番号の先頭1桁になります。"},
                {"do": "type", "path": department_new, "target": "#id_name", "value": "企画部",
                 "say": "部署名を入力します。"},
                {"do": "say", "path": department_new, "target": "#id_code",
                 "say": "部署コードは、まだ使っていない番号（5〜9）から選べます。"},
                {"do": "click", "path": department_new, "target": "button[name=preview]",
                 "say": "「部署を登録」を押して、内容を確認します。", "navigates": True},
                {"do": "say", "path": department_new, "target": "main h1", "text": "確認", "exact": True,
                 "say": "登録内容の確認画面です。"},
                {"do": "click", "path": department_new, "target": "main form button[type=submit]",
                 "text": "部署を登録する", "exact": True, "say": "「部署を登録する」を押します。", "navigates": True},
                {"do": "say", "path": "/management/departments/", "target": "main h1",
                 "say": "部署を登録しました。この部署を選ぶと、コード5から始まる社員番号を採番します。"},
            ],
        },
        {
            "key": "deactivate",
            "title": "社員の利用を停止する",
            "summary": "退職などで利用しなくなった社員は、削除せずに利用を停止します。勤怠記録と申請履歴は残ります。",
            "steps": [
                "業務管理者でログインし、「社員管理」で中村 陽菜さん（30002）を開く",
                "「利用を停止」を開き、停止の理由を入力する",
                "「利用を停止する」を押す",
            ],
            "check": "社員の状態が「停止中」になり、本人がログインできなくなること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": status_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": "中村 陽菜さんの利用を停止します。"},
                {"do": "say", "path": EMPLOYEES, "target": "main .alert-warning",
                 "say": "停止すると本人はログインできなくなりますが、勤怠記録と申請履歴は削除されません。"},
                {"do": "type", "path": EMPLOYEES, "target": "#status-reason", "value": "退職のため（デモ）",
                 "say": "停止の理由を入力します（操作履歴に残ります）。"},
                {"do": "click", "path": EMPLOYEES, "target": "main form button[type=submit]",
                 "text": "利用を停止する", "exact": True, "say": "「利用を停止する」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": FLASH,
                 "say": "利用を停止しました。停止中の社員の打刻漏れは、管理者が代理で申請できます。"},
            ],
            "missing": None if status_url else "中村さんのデータがありません。",
        },
        {
            "key": "proxy",
            "title": "利用停止中の社員の代理申請",
            "summary": "退職などで本人が申請できない社員の打刻漏れを、業務管理者が理由と確認資料を記録して代理申請します。",
            "steps": [
                f"業務管理者でログインし、「月次詳細と出力」で小林 拓也さん（20003・利用停止）の{last_month_label}を開く",
                f"{_label(pday)}の「代理で修正を申請」から、勤務時間・理由・確認資料を入力して申請する",
                "「業務管理者（2人目）」に切り替えて、その代理申請を承認する",
            ],
            "check": "申請一覧に「代理」の申請として表示され、申請した管理者とは別の管理者が承認できること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": proxy_month_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": f"利用停止中の小林 拓也さんの{last_month_label}です。{_label(pday)}の打刻がありません。"},
                {"do": "click", "path": EMPLOYEES, "target": f"a[href$='/proxy-correction/{pday.day}/']",
                 "say": f"{_label(pday)}の「代理で修正を申請」を押します。"},
                {"do": "check", "path": EMPLOYEES, "target": "input[name=clock_in_op][value=add]",
                 "say": "出勤を「追加」します。"},
                {"do": "fill", "path": EMPLOYEES, "target": "#id_clock_in_at", "value": _at(pday, "09:00"),
                 "say": "出勤 9:00 を入力します。"},
                {"do": "check", "path": EMPLOYEES, "target": "input[name=clock_out_op][value=add]",
                 "say": "退勤も「追加」します。"},
                {"do": "fill", "path": EMPLOYEES, "target": "#id_clock_out_at", "value": _at(pday, "18:00"),
                 "say": "退勤 18:00 を入力します。"},
                {"do": "click", "path": EMPLOYEES, "target": "[data-e03-add-break]", "say": "休憩を追加します。"},
                {"do": "fill", "path": EMPLOYEES, "target": "[name='breaks-0-started_at']",
                 "value": _at(pday, "12:00"), "say": "休憩の開始 12:00 を入力します。"},
                {"do": "fill", "path": EMPLOYEES, "target": "[name='breaks-0-ended_at']",
                 "value": _at(pday, "13:00"), "say": "休憩の終了 13:00 を入力します。"},
                {"do": "type", "path": EMPLOYEES, "target": "#id_reason", "value": "出張先から直帰し、打刻できなかったため。",
                 "say": "修正理由を入力します。"},
                {"do": "type", "path": EMPLOYEES, "target": "#id_proxy_reason", "value": "本人は退職済みで申請できないため。",
                 "say": "代理で申請する理由を入力します。"},
                {"do": "type", "path": EMPLOYEES, "target": "#id_evidence_name", "value": "出張報告書",
                 "say": "確認に使った資料の名前を入力します。"},
                {"do": "fill", "path": EMPLOYEES, "target": "#id_evidence_date", "value": f"{pday:%Y-%m-%d}",
                 "say": "資料の日付を入力します。"},
                {"do": "type", "path": EMPLOYEES, "target": "#id_evidence_method", "value": "上長が原本を確認",
                 "say": "確認の方法を入力します。"},
                {"do": "click", "path": EMPLOYEES, "target": "main form button[type=submit]",
                 "text": "内容を確認", "exact": True, "say": "「内容を確認」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": "main h1", "text": "確認", "exact": True,
                 "say": "代理申請の内容を確認します。"},
                {"do": "click", "path": EMPLOYEES, "target": "main form button[type=submit]",
                 "text": "申請する", "exact": True, "say": "「申請する」を押します。", "navigates": True},
                {"do": "say", "target": FLASH, "say": "代理申請しました。申請した本人（佐藤）は、この申請を審査できません。"},
                {"do": "login", "role": "admin2", "next": f"{queue}?kind=proxy"},
                {"do": "click", "path": queue, "target": "a.request-item", "text": "20003",
                 "say": "2人目の業務管理者（高橋 健一）に切り替え、小林さんの代理申請を選びます。"},
                {"do": "waitFor", "path": queue, "target": "a.request-item--current", "text": "20003"},
                {"do": "say", "path": queue, "target": ".review-card",
                 "say": "代理申請の理由と確認資料も表示されます。"},
                {"do": "click", "path": queue, "target": "button[name=action][value=approve]",
                 "say": "「承認する」を押します。", "navigates": True},
                {"do": "say", "target": FLASH, "say": "承認しました。小林さんの勤怠に反映されます。"},
            ],
            "missing": None if proxy_month_url else "小林さんのデータがありません。",
        },
        {
            "key": "audit",
            "title": "操作履歴を確認する",
            "summary": "承認・差戻し・月次確定・権限変更などの操作を、だれが・いつ・何を変えたか追跡できます。",
            "steps": [
                "業務管理者で「操作履歴」を開く",
                "操作の種類で「修正申請の承認」を選んで検索する",
                "操作を1件開き、変更前後の値を確認する",
            ],
            "check": "操作が履歴に残り、操作した人・日時・変更前後の値が表示されること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": audit},
                {"do": "say", "path": audit, "target": "main h1",
                 "say": "操作履歴です。業務の操作は、画面から変更・削除できない形で記録しています。"},
                {"do": "fill", "path": audit, "target": "#a05-action", "value": "correction_approve",
                 "say": "操作の種類で「修正申請の承認」を選びます。"},
                {"do": "click", "path": audit, "target": "main form button[type=submit]", "text": "検索",
                 "exact": True, "say": "「検索する」を押します。"},
                {"do": "click", "path": audit, "query": "action=correction_approve", "target": "a.table-link",
                 "say": "承認の操作を1件選びます。"},
                {"do": "say", "path": audit, "query": "selected=", "target": "#audit-selected",
                 "say": "操作した人・日時・対象と、変更前後の値を確認できます。"},
            ],
        },
    ]

    # ------------------------------------------------------------------
    # 業務ルール・セキュリティの確認
    # ------------------------------------------------------------------
    rules = [
        {
            "key": "self_approval",
            "title": "自分の申請は承認できない",
            "summary": "業務管理者が自分の勤怠を自分で承認できないようにしています（不正防止）。",
            "steps": [
                "業務管理者（佐藤）でログインし、「申請一覧と詳細」で佐藤 美咲さん本人の申請を開く",
                "「承認する」ボタンがなく、審査できない旨の案内が出ることを確かめる",
                "「業務管理者（2人目）」に切り替えて同じ申請を開くと、承認できることを確かめる",
            ],
            "check": "本人では審査できず、2人目の業務管理者なら承認できること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": f"{queue}?selected={own_pending_pk}"},
                {"do": "say", "path": queue, "target": "a.request-item--current", "text": "40001",
                 "say": "業務管理者（佐藤 美咲）が、自分自身の申請を開きました。"},
                {"do": "say", "path": queue, "target": ".review-card .alert-warning",
                 "say": "「承認する」ボタンは表示されず、自分自身の申請は審査できないと案内します。"},
                {"do": "login", "role": "admin2", "next": f"{queue}?selected={own_pending_pk}"},
                {"do": "say", "path": queue, "target": "button[name=action][value=approve]",
                 "say": "2人目の業務管理者（高橋 健一）なら承認できます。"},
            ],
            "missing": None if own_pending_pk else "佐藤さん本人の審査中の申請がありません。",
        },
        {
            "key": "self_finalize",
            "title": "自分の月次勤怠は確定できない",
            "summary": "業務管理者は、自分自身の月次勤怠を確定・解除できません。別の管理者が行います。",
            "steps": [
                f"業務管理者（佐藤）でログインし、「月次詳細と出力」で佐藤 美咲さん本人の{last_month_label}を開く",
                "「月次確定する」ボタンがなく、案内が表示されることを確かめる",
            ],
            "check": "「自分自身の月次勤怠は、確定・解除できません」と表示されること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": own_month_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": f"業務管理者（佐藤 美咲）が、自分自身の{last_month_label}の月次詳細を開きました。"},
                {"do": "say", "path": EMPLOYEES, "target": "main .alert-warning", "text": "自分自身",
                 "say": "「月次確定する」ボタンは表示されず、別の管理者が行うよう案内します。"},
            ],
            "missing": None if own_month_url else "佐藤さんのデータがありません。",
        },
        {
            "key": "two_admins",
            "title": "業務管理者は2人未満にできない",
            "summary": "承認者がいなくならないよう、有効な業務管理者が2人未満になる権限の取消を拒否します。",
            "steps": [
                "業務管理者でログインし、「権限管理」で高橋 健一さん（30001）を開く",
                "「一般社員」を選び、変更理由を入力して「内容を確認」→「管理権限を取り消す」を押す",
            ],
            "check": "「有効な業務管理者は2人以上必要です」と表示され、権限が変わらないこと。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": role_url},
                {"do": "say", "path": EMPLOYEES, "target": "main h1",
                 "say": "高橋 健一さんの業務管理者権限を取り消してみます。いま有効な業務管理者は2人です。"},
                {"do": "check", "path": EMPLOYEES, "target": "input[name=desired_role][value=employee]",
                 "say": "変更後の権限に「一般社員」を選びます。"},
                {"do": "type", "path": EMPLOYEES, "target": "[name=change_reason]",
                 "value": "デモ：権限の取消を試す", "say": "変更理由を入力します。"},
                {"do": "click", "path": EMPLOYEES, "target": "[data-role-preview]",
                 "say": "「内容を確認」で、変更内容を確認します。"},
                {"do": "click", "path": EMPLOYEES, "target": "[data-role-submit]",
                 "say": "「管理権限を取り消す」を押します。", "navigates": True},
                {"do": "say", "path": EMPLOYEES, "target": ".alert-danger",
                 "say": "有効な業務管理者が2人未満になるため、取消は拒否されました。"},
            ],
            "missing": None if role_url else "高橋さんのデータがありません。",
        },
        {
            "key": "finalized_locked",
            "title": "確定済みの月は修正申請できない",
            "summary": "月次確定した月の勤怠は、打刻・修正申請で変更できません。変更するには、管理者が理由を付けて確定を解除します。",
            "steps": [
                "一般社員でログインし、「自分の勤怠」で前々月を開く",
                "日別の「詳細」を開く",
                "「修正を申請する」ボタンがなく、確定済みの案内が表示されることを確かめる",
            ],
            "check": "「対象月は確定済みです」と表示され、修正を申請できないこと。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": f"{monthly}?month={two_months_ago:%Y-%m}"},
                {"do": "say", "path": monthly, "target": "main h1",
                 "say": f"{two_months_label}の勤怠です。この月は管理者が確定済みです。"},
                {"do": "go", "url": locked_daily, "say": f"{_label(locked_day)}の日別詳細を開きます。"},
                {"do": "say", "path": locked_daily, "target": "main .alert", "text": "確定済み",
                 "say": "確定済みの月は「修正を申請する」ボタンが表示されず、管理者への相談を案内します。"},
            ],
        },
        {
            "key": "forbidden",
            "title": "一般社員は管理者画面を開けない",
            "summary": "権限の確認は画面の表示だけでなく、サーバー側で毎回行います。URL を直接入力しても開けません。",
            "steps": [
                "一般社員でログインする",
                "アドレスバーに /management/ を入力して開く",
            ],
            "check": "「この画面にはアクセスできません」と表示されること。",
            "autoplay": [
                {"do": "login", "role": "employee", "next": home},
                {"do": "say", "path": home, "target": "#side-navigation",
                 "say": "一般社員のメニューには、管理者画面への入口がありません。"},
                {"do": "go", "url": management},
                {"do": "say", "path": management, "target": "main h1",
                 "say": "URL を直接入力しても、サーバーが権限を確認して表示を拒否します。"},
            ],
        },
    ]

    categories = [
        {
            "key": "employee", "label": "一般社員の機能", "icon": "fa-regular fa-user",
            "description": "毎日の打刻と、自分の勤怠の確認・修正申請。",
            "scenarios": employee,
        },
        {
            "key": "admin", "label": "業務管理者の機能", "icon": "fa-solid fa-user-gear",
            "description": "全社員の勤怠管理、申請の審査、月次確定と出力、社員・部署の管理。",
            "scenarios": admin,
        },
        {
            "key": "rules", "label": "業務ルール・セキュリティの確認", "icon": "fa-solid fa-shield-halved",
            "description": "不正や誤操作を防ぐために、サーバー側で確認している決まり。",
            "scenarios": rules,
        },
    ]
    for category in categories:
        for scenario in category["scenarios"]:
            scenario["id"] = f"{category['key']}-{scenario['key']}"
            # 前提のデータがないシナリオも、初期化してから再生できるようにする。
            # 手順の URL などは初期化後のシナリオ画面で作り直したもの（demo.js が読み直す）を使う。
            scenario["needs_reset"] = bool(scenario.get("missing"))
    return categories


def autoplay_scripts(categories):
    """自動再生できるシナリオの手順（static/js/demo.js に JSON で渡す）。"""
    return {
        scenario["id"]: {
            "title": scenario["title"], "steps": scenario["autoplay"], "needsReset": scenario["needs_reset"],
        }
        for category in categories
        for scenario in category["scenarios"]
        if scenario.get("autoplay")
    }


def autoplay_playlist(scripts):
    """「すべて続けて再生」の順番（自動再生できるシナリオだけ）。一覧にないシナリオは最後に続ける。"""
    order = [scenario_id for scenario_id in PLAYLIST if scenario_id in scripts]
    return order + [scenario_id for scenario_id in scripts if scenario_id not in order]
