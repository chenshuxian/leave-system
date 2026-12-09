from datetime import date

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.services import HR_GROUP_NAME
from apps.leave.models import LeaveBalance, LeaveType
from apps.leave.rules import annual_leave_hours, completed_service_years
from apps.leave.services import eligible_leave_types, ensure_balances
from tests.factories import make_employee

# --- 休假年資（第 7 條） -------------------------------------------------


@pytest.mark.parametrize(
    ("start", "year", "days"),
    [
        (date(2020, 1, 2), 2020, 0),  # 到職當年沒有休假
        (date(2020, 1, 2), 2021, 7),  # 1 月到職，次年全額 7 日
        (date(2020, 1, 2), 2022, 7),
        (date(2020, 1, 2), 2023, 14),  # 滿 3 年，第 4 年起 14 日
        (date(2020, 1, 2), 2026, 21),  # 滿 6 年，第 7 年起 21 日
        (date(2020, 1, 2), 2029, 28),  # 滿 9 年，第 10 年起 28 日
        (date(2020, 1, 2), 2034, 30),  # 滿 14 年，第 15 年起 30 日
        (date(2020, 1, 2), 2045, 30),
        (date(2019, 3, 1), 2021, 7),  # 2 月以後到職：第 3 年起依年資
        (date(2019, 3, 1), 2023, 14),
        (date(2017, 6, 1), 2026, 21),  # 年資滿 8 年仍是 21 日
    ],
)
def test_annual_leave_by_seniority(start, year, days):
    assert annual_leave_hours(start, year) == days * 8


@pytest.mark.parametrize(
    ("start", "hours"),
    [
        (date(2025, 2, 1), 51),  # 11 個月：7*8*11/12 = 51.3
        (date(2025, 7, 15), 28),  # 6 個月：28
        (date(2025, 12, 1), 5),  # 1 個月：4.67 → 5
    ],
)
def test_first_year_prorated_for_february_or_later(start, hours):
    assert annual_leave_hours(start, 2026) == hours


def test_no_seniority_date_means_no_annual_leave():
    assert annual_leave_hours(None, 2026) == 0


def test_completed_service_years():
    assert completed_service_years(date(2020, 1, 5), 2026) == 6
    assert completed_service_years(date(2020, 2, 1), 2026) == 5
    assert completed_service_years(date(2027, 1, 1), 2026) == 0


# --- 預載假別 -------------------------------------------------------------


@pytest.mark.django_db
def test_seeded_leave_types_match_regulation():
    t = {lt.code: lt for lt in LeaveType.objects.all()}
    assert len(t) == 15
    assert t["personal"].quota_hours == 56
    assert t["family_care"].parent == t["personal"]
    assert t["mental_health"].parent == t["personal"]
    assert t["mental_health"].quota_hours == 24
    assert t["sick"].quota_hours == 224
    assert t["sick"].proof_threshold_hours == 16
    assert t["marriage"].quota_hours == 112
    assert t["maternity"].quota_hours == 336
    assert t["maternity"].allow_hourly is False
    assert t["extended_sick"].skip_non_workdays is False
    assert t["menstrual"].gender == "F"


# --- 可申請假別與餘額 ---------------------------------------------------


@pytest.mark.django_db
def test_male_employee_does_not_see_female_only_types():
    emp = make_employee(gender="M", hire_date=date(2020, 1, 2))
    codes = {lt.code for lt in eligible_leave_types(emp, 2026)}
    assert {"menstrual", "prenatal", "maternity", "miscarriage"}.isdisjoint(codes)
    assert {"personal", "sick", "annual", "paternity", "bereavement"} <= codes


@pytest.mark.django_db
def test_female_employee_sees_female_types():
    emp = make_employee(gender="F", hire_date=date(2020, 1, 2))
    codes = {lt.code for lt in eligible_leave_types(emp, 2026)}
    assert {"menstrual", "prenatal", "maternity", "miscarriage"} <= codes


@pytest.mark.django_db
def test_new_hire_cannot_take_annual_leave_in_first_year():
    emp = make_employee(hire_date=date(2026, 3, 1))
    assert "annual" not in {lt.code for lt in eligible_leave_types(emp, 2026)}


@pytest.mark.django_db
def test_ensure_balances_creates_yearly_rows():
    emp = make_employee(hire_date=date(2020, 1, 2))
    bals = ensure_balances(emp, 2026)
    assert set(bals) == {"personal", "family_care", "mental_health", "sick", "annual"}
    assert bals["annual"].quota_hours == 21 * 8
    assert bals["personal"].remaining_hours == 56


@pytest.mark.django_db
def test_seniority_start_date_overrides_hire_date():
    emp = make_employee(hire_date=date(2025, 1, 2), seniority_start_date=date(2015, 1, 2))
    assert ensure_balances(emp, 2026)["annual"].quota_hours == 28 * 8


@pytest.mark.django_db
def test_recalculates_quota_unless_manually_overridden():
    emp = make_employee(hire_date=date(2020, 1, 2))
    bal = ensure_balances(emp, 2026)["annual"]
    emp.hire_date = date(2010, 1, 2)
    emp.save()
    assert ensure_balances(emp, 2026)["annual"].quota_hours == 30 * 8

    bal.refresh_from_db()
    bal.quota_hours = 100
    bal.manual_override = True
    bal.save()
    emp.hire_date = date(2020, 1, 2)
    emp.save()
    assert ensure_balances(emp, 2026)["annual"].quota_hours == 100


@pytest.mark.django_db
def test_hr_changing_leave_type_quota_takes_effect():
    emp = make_employee(hire_date=date(2020, 1, 2))
    ensure_balances(emp, 2026)
    LeaveType.objects.filter(code="personal").update(quota_hours=80)
    assert ensure_balances(emp, 2026)["personal"].quota_hours == 80


def test_remaining_hours_counts_carry_over_used_and_reserved():
    bal = LeaveBalance(quota_hours=56, carried_over_hours=8, used_hours=10, reserved_hours=4)
    assert bal.total_hours == 64
    assert bal.remaining_hours == 50


# --- 畫面與權限 ---------------------------------------------------------


@pytest.mark.django_db
def test_my_balances_page_shows_remaining(client):
    emp = make_employee(gender="F", hire_date=date(2020, 1, 2))
    client.force_login(emp)
    html = client.get(reverse("leave:my_balances")).content.decode()
    assert "事假" in html and "7 日" in html
    assert "生理假" in html
    assert "與事假共用" in html


@pytest.mark.django_db
def test_hr_role_grants_admin_access_and_group():
    hr = make_employee("H001", roles=[Role.HR])
    hr.refresh_from_db()
    assert hr.is_staff
    group = Group.objects.get(name=HR_GROUP_NAME)
    assert hr.groups.filter(pk=group.pk).exists()
    assert hr.has_perm("leave.change_leavetype")
    assert hr.has_perm("workcalendar.add_holiday")
    assert not hr.has_perm("accounts.delete_employee")


@pytest.mark.django_db
def test_removing_hr_role_revokes_admin_access(client):
    admin = make_employee("H000", roles=[Role.HR])
    hr = make_employee("H001", roles=[Role.HR])
    client.force_login(admin)
    client.post(
        reverse("accounts:employee_edit", args=[hr.pk]),
        {"username": "H001", "name": "前人事", "email": "h001@example.com", "roles": []},
    )
    hr.refresh_from_db()
    assert not hr.is_staff
    assert not hr.groups.exists()


@pytest.mark.django_db
def test_hr_can_open_leave_type_admin(client):
    client.force_login(make_employee("H001", roles=[Role.HR]))
    assert client.get("/admin/leave/leavetype/").status_code == 200
    assert client.get("/admin/leave/leavetype/add/").status_code == 403
    assert client.get("/admin/accounts/employee/").status_code == 403
