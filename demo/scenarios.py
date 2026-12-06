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
    {"do": "check", "target": CSS, "say": 説明}              チェックボックス・ラジオボタンを選ぶ
    {"do": "click", "target": CSS, "say": 説明, "navigates": True/False}
    {"do": "waitFor", "target": CSS}                         対象が表示されるまで待つ
共通の指定
    "path"：この画面（URL の先頭）で実行する。画面が切り替わるまで待つ。
    "query"：URL の検索条件（?以降）にこの文字が含まれるまで待つ。
    "text"：対象（または対象を含む行・カード）に含まれる文字で絞り込む。
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from corrections.models import CorrectionRequest

from .accounts import ROLES_BY_KEY

LOGIN = "/accounts/login/"


def _employee_pk(number):
    return get_user_model().objects.filter(employee_number=number).values_list("pk", flat=True).first()


def _correction_pk(number, status):
    return (
        CorrectionRequest.objects.filter(employee__employee_number=number, status=status)
        .order_by("-created_at").values_list("pk", flat=True).first()
    )


def build_categories():
    """区分ごとのシナリオ一覧（画面表示と自動再生の両方に使う）。"""
    today = timezone.localdate()
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    last_month_label = f"{last_month.year}年{last_month.month}月"

    employee_pk = _employee_pk(ROLES_BY_KEY["employee"].number)
    admin2_pk = _employee_pk(ROLES_BY_KEY["admin2"].number)
    pending_pk = _correction_pk("10002", CorrectionRequest.Status.PENDING)
    own_pending_pk = _correction_pk(ROLES_BY_KEY["admin"].number, CorrectionRequest.Status.PENDING)

    home = reverse("attendance:home")
    monthly = reverse("attendance:monthly")
    corrections = reverse("corrections:list")
    management = "/management/"
    queue = reverse("management:corrections")

    month_url = (
        reverse("management:employee_month", args=[employee_pk, last_month.year, last_month.month])
        if employee_pk else None
    )
    role_url = reverse("management:employee_role", args=[admin2_pk]) if admin2_pk else None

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
                {"do": "click", "path": monthly, "target": "a[data-open-details]",
                 "say": "「グラフを表示」を押します。"},
                {"do": "say", "path": monthly, "target": "#e02-chart",
                 "say": "勤務時間をグラフで確認できます。色だけに頼らず、数値でも読めるようにしています。"},
            ],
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
                {"do": "say", "path": "/employee/corrections/", "target": ".alert-plain",
                 "say": "管理者が入力した差戻し理由です。休憩が入っていなかったようです。"},
                {"do": "say", "path": "/employee/corrections/", "target": "main a.btn-primary",
                 "text": "再申請", "say": "「再申請する」から、内容を直して申請し直せます（ここから先はご自身でどうぞ）。"},
            ],
        },
    ]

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
                {"do": "say", "path": management, "target": ".flash-messages .alert",
                 "say": "承認しました。勤怠に反映され、本人へ通知が届きます。操作履歴にも記録されます。"},
            ],
            "missing": None if pending_pk else "鈴木さんの審査中の申請がありません。",
        },
        {
            "key": "finalize",
            "title": "前月の勤怠を月次確定する",
            "summary": f"{last_month_label}の勤怠を照合して確定し、CSV の出力IDを作ります。確定した月は打刻・申請で変更できなくなります。",
            "steps": [
                "業務管理者でログインし、左メニューの「月次詳細と出力」を開く",
                f"社員「山田 太郎」、対象月「{last_month_label}」を選んで表示する",
                "照合のチェックを入れて「月次確定する」を押し、「CSVの出力IDを作成」を押す",
            ],
            "check": "状態が「確定済み」になり、CSV をダウンロードできること。",
            "autoplay": [
                {"do": "login", "role": "admin", "next": month_url},
                {"do": "say", "path": "/management/employees/", "target": "main h1",
                 "say": f"山田 太郎さんの{last_month_label}の月次詳細です。"},
                {"do": "check", "path": "/management/employees/", "target": "input[name=checked_no_record]",
                 "say": "別に管理している資料と照合したことを確認して、チェックを入れます。"},
                {"do": "click", "path": "/management/employees/",
                 "target": "form[action$='/finalize/'] button[type=submit]",
                 "say": "「月次確定する」を押します。", "navigates": True},
                {"do": "say", "path": "/management/employees/", "target": ".flash-messages .alert",
                 "say": "確定しました。確定した時点の内容を保存し、本人へ通知します。"},
                {"do": "say", "path": "/management/employees/", "target": "form[action$='/csv/'] button",
                 "say": "確定した内容は CSV で出力できます（ここから先はご自身でどうぞ）。"},
            ],
            "missing": None if month_url else "山田さんのデータがありません。",
        },
    ]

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
                {"do": "say", "path": "/management/employees/", "target": "main h1",
                 "say": "高橋 健一さんの業務管理者権限を取り消してみます。いま有効な業務管理者は2人です。"},
                {"do": "check", "path": "/management/employees/", "target": "input[name=desired_role][value=employee]",
                 "say": "変更後の権限に「一般社員」を選びます。"},
                {"do": "type", "path": "/management/employees/", "target": "[name=change_reason]",
                 "value": "デモ：権限の取消を試す", "say": "変更理由を入力します。"},
                {"do": "click", "path": "/management/employees/", "target": "[data-role-preview]",
                 "say": "「内容を確認」で、変更内容を確認します。"},
                {"do": "click", "path": "/management/employees/", "target": "[data-role-submit]",
                 "say": "「管理権限を取り消す」を押します。", "navigates": True},
                {"do": "say", "path": "/management/employees/", "target": ".alert-danger",
                 "say": "有効な業務管理者が2人未満になるため、取消は拒否されました。"},
            ],
            "missing": None if role_url else "高橋さんのデータがありません。",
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

    manual_admin = [
        {
            "key": "employee_create",
            "title": "社員を登録する（社員番号の自動採番）",
            "summary": "部署を選ぶと、部署コードから社員番号を自動で採番し、初期パスワードを発行します。",
            "steps": [
                "業務管理者でログインし、「社員一覧」から「社員を登録」を開く",
                "氏名・部署・入社日を入力して確認し、登録する",
                "表示された社員番号と初期パスワードでログインし、パスワード変更を求められることを確かめる",
            ],
            "check": "部署コードで始まる5桁の社員番号が発行され、初回ログイン時にパスワード変更画面が開くこと。",
        },
        {
            "key": "proxy",
            "title": "利用停止中の社員の代理申請",
            "summary": "退職などで本人が申請できない社員の打刻漏れを、業務管理者が理由と確認資料を記録して代理申請します。",
            "steps": [
                "業務管理者でログインし、「月次詳細と出力」で小林 拓也さん（20003・利用停止）の前月を開く",
                "記録のない平日の「代理申請」から、勤務時間・理由・確認資料を入力して申請する",
                "「業務管理者（2人目）」に切り替えて、その代理申請を承認する",
            ],
            "check": "申請一覧に「代理」の申請として表示され、別の管理者が承認できること。",
        },
        {
            "key": "audit",
            "title": "操作履歴を確認する",
            "summary": "承認・差戻し・月次確定・権限変更などの操作を、だれが・いつ・何を変えたか追跡できます。",
            "steps": [
                "ほかのシナリオを試したあと、業務管理者で「操作履歴」を開く",
                "操作を1件開き、変更前後の値を確認する",
            ],
            "check": "試した操作が履歴に残り、変更前後の値が表示されること。",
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
            "description": "全社員の勤怠管理、申請の審査、月次確定と出力。",
            "scenarios": admin + manual_admin,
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
            if scenario.get("missing"):
                scenario["autoplay"] = None
    return categories


def autoplay_scripts(categories):
    """自動再生できるシナリオの手順（static/js/demo.js に JSON で渡す）。"""
    return {
        scenario["id"]: {"title": scenario["title"], "steps": scenario["autoplay"]}
        for category in categories
        for scenario in category["scenarios"]
        if scenario.get("autoplay")
    }
