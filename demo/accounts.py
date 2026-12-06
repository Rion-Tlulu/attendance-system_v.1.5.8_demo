"""デモプレイで使う架空の部署・社員と、ワンクリックでログインできる区分（役割）。

氏名・部署はすべて架空のもの。パスワードはデモ環境の画面に表示する（本来の環境では使わない）。
"""

from dataclasses import dataclass

# デモ用アカウント共通のパスワード（ログイン画面に表示する。8〜16文字の条件を満たす）。
DEMO_PASSWORD = "DemoPlay2026"

DEPARTMENTS = [
    # (採番用コード, 部署名)
    (1, "開発部"),
    (2, "営業部"),
    (3, "総務部"),
    (4, "人事部"),
]


@dataclass(frozen=True)
class DemoPerson:
    number: str
    last_name: str
    first_name: str
    department: str
    is_business_admin: bool = False
    # 在籍しているか（False は利用停止・退職済みの社員）
    active: bool = True


PEOPLE = [
    DemoPerson("10001", "山田", "太郎", "開発部"),
    DemoPerson("10002", "鈴木", "花子", "開発部"),
    DemoPerson("10003", "田中", "翔太", "開発部"),
    DemoPerson("20001", "伊藤", "さくら", "営業部"),
    DemoPerson("20002", "渡辺", "大輔", "営業部"),
    DemoPerson("20003", "小林", "拓也", "営業部", active=False),
    DemoPerson("30001", "高橋", "健一", "総務部", is_business_admin=True),
    DemoPerson("30002", "中村", "陽菜", "総務部"),
    DemoPerson("40001", "佐藤", "美咲", "人事部", is_business_admin=True),
]


@dataclass(frozen=True)
class DemoRole:
    """ワンクリックでログインできる区分（役割）。"""

    key: str
    label: str
    number: str
    description: str
    icon: str

    @property
    def person(self):
        return next(person for person in PEOPLE if person.number == self.number)


ROLES = [
    DemoRole(
        key="employee",
        label="一般社員",
        number="10001",
        description="出退勤・休憩の打刻、勤怠の確認、修正申請、通知の確認を試せます。",
        icon="fa-regular fa-user",
    ),
    DemoRole(
        key="admin",
        label="業務管理者",
        number="40001",
        description="全社員の勤怠確認、修正申請の承認・差戻し、月次確定、CSV出力、社員・部署・権限の管理を試せます。",
        icon="fa-solid fa-user-gear",
    ),
    DemoRole(
        key="admin2",
        label="業務管理者（2人目）",
        number="30001",
        description="1人目の業務管理者が出した申請を承認するなど、自己承認の防止を確かめるときに使います。",
        icon="fa-solid fa-user-shield",
    ),
]

ROLES_BY_KEY = {role.key: role for role in ROLES}


def role_for_number(employee_number):
    """社員番号に対応するデモの区分（なければ None）。"""
    return next((role for role in ROLES if role.number == employee_number), None)
