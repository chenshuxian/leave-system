"""建立展示資料：各角色職員、國定假日、各種狀態的假單。

    python manage.py seed_demo

已經建立過（存在員工編號 D001）就只更新假日，不重複建立人員與假單。
"""

from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from apps.accounts.models import Employee, Gender, Role
from apps.approval import workflow
from apps.calendar.holidays_tw import load_holidays
from apps.calendar.services import load_calendar
from apps.leave.models import LeaveType
from apps.leave.submission import SubmissionError, submit_request

DEMO_PASSWORD = "Demo-1234"

PEOPLE = [
    # 員工編號, 姓名, 性別, 到職日, 角色
    ("admin", "系統管理員", Gender.MALE, date(2015, 1, 5), [Role.ADMIN]),
    ("D001", "陳總幹事", Gender.MALE, date(2010, 3, 1), [Role.DIRECTOR]),
    ("V001", "林副總", Gender.FEMALE, date(2012, 8, 1), [Role.DEPUTY]),
    ("H001", "張人事", Gender.FEMALE, date(2016, 2, 15), [Role.HR]),
    ("E001", "王小明", Gender.MALE, date(2019, 7, 1), []),
    ("E002", "李美華", Gender.FEMALE, date(2021, 9, 1), []),
    ("E003", "黃志豪", Gender.MALE, date(2014, 4, 1), []),
    ("E004", "吳佳玲", Gender.FEMALE, date(2023, 1, 3), []),
    ("E005", "蔡文傑", Gender.MALE, date(2024, 5, 20), []),
    ("E006", "許雅婷", Gender.FEMALE, date(2018, 11, 1), []),
]


def _at(d: date, t: time):
    return timezone.make_aware(datetime.combine(d, t))


class Command(BaseCommand):
    help = "建立展示資料（職員、國定假日、各種狀態的假單）"

    def handle(self, *args, **options):
        n = load_holidays()
        self.stdout.write(f"國定假日：{n} 筆已寫入或更新。")
        if Employee.objects.filter(username="D001").exists():
            self.stdout.write(self.style.WARNING("展示人員已存在，略過建立人員與假單。"))
            return
        # 展示假單不寄通知信，避免一次塞滿測試信箱
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend"):
            with transaction.atomic():
                people = self._people()
                self._requests(people)
        self.stdout.write(self.style.SUCCESS("展示資料建立完成。所有帳號密碼都是 " + DEMO_PASSWORD))
        for no, name, _g, _h, roles in PEOPLE:
            label = "、".join(Role(r).label for r in roles) or "一般職員"
            self.stdout.write(f"  {no:6} {name}（{label}）")

    def _people(self) -> dict[str, Employee]:
        people = {}
        for no, name, gender, hired, roles in PEOPLE:
            emp = Employee.objects.filter(username=no).first()
            if emp is None:
                emp = Employee.objects.create_employee(
                    no,
                    name,
                    password=DEMO_PASSWORD,
                    roles=roles,
                    email=f"{no.lower()}@demo.example",
                    department="工策會",
                    gender=gender,
                    hire_date=hired,
                    seniority_start_date=hired,
                )
            emp.must_change_password = False
            if no == "admin":
                emp.is_staff = emp.is_superuser = True
            emp.save()
            people[no] = emp
        return people

    def _workdays(self) -> tuple[list[date], list[date]]:
        """今天以前與以後的工作日（各 15 天內），讓展示假單落在合理日期。"""
        today = timezone.localdate()
        cal = load_calendar(today - timedelta(days=40), today + timedelta(days=40))
        past = [today - timedelta(days=i) for i in range(1, 40) if cal.is_workday(today - timedelta(days=i))]
        future = [
            today + timedelta(days=i) for i in range(1, 40) if cal.is_workday(today + timedelta(days=i))
        ]
        return past, future

    def _submit(self, who, code, start, end, sub, reason):
        try:
            with transaction.atomic():
                return submit_request(who, LeaveType.objects.get(code=code), start, end, sub, reason)
        except SubmissionError as exc:
            self.stdout.write(self.style.WARNING(f"略過 {who.name} 的假單：{'；'.join(exc.errors)}"))
            return None

    def _requests(self, p):
        past, future = self._workdays()
        am, noon, pm, close = time(8), time(12), time(13, 30), time(17, 30)
        day = lambda d: (_at(d, am), _at(d, close))  # noqa: E731

        def run(req, steps):
            if req is None:
                return
            for action, user, comment in steps:
                getattr(workflow, action)(req, user, comment)

        # 已核准：一般流程
        run(
            self._submit(p["E001"], "sick", _at(past[2], am), _at(past[2], noon), p["E002"], "感冒看診"),
            [("approve", p["E002"], "OK"), ("approve", p["H001"], ""), ("approve", p["D001"], "准")],
        )
        # 已核准：總幹事本人請假，副總代簽總幹事那關
        run(
            self._submit(p["D001"], "annual", *day(past[4]), p["V001"], "家庭旅遊"),
            [("approve", p["V001"], "代理"), ("approve", p["H001"], ""), ("approve", p["V001"], "代簽")],
        )
        # 待代理人核定
        self._submit(p["E002"], "personal", *day(future[3]), p["E001"], "辦理戶政事務")
        # 待人事確認
        run(
            self._submit(p["E003"], "annual", _at(future[5], am), _at(future[6], close), p["E006"], "出國"),
            [("approve", p["E006"], "")],
        )
        # 待總幹事核可
        run(
            self._submit(p["E006"], "annual", *day(future[8]), p["E003"], "陪家人看診"),
            [("approve", p["E003"], ""), ("approve", p["H001"], "")],
        )
        # 人事本人請假：人事確認改由副總代簽（目前待副總）
        run(
            self._submit(p["H001"], "personal", _at(future[2], pm), _at(future[2], close), p["E004"], "私事"),
            [("approve", p["E004"], "")],
        )
        # 已退回
        run(
            self._submit(p["E005"], "personal", *day(future[1]), p["E004"], "私事"),
            [("approve", p["E004"], ""), ("reject", p["H001"], "當週業務繁忙，請改期。")],
        )
        # 已撤回
        run(
            self._submit(p["E004"], "sick", _at(future[4], am), _at(future[4], noon), p["E005"], "回診"),
            [("withdraw", p["E004"], "改期")],
        )
