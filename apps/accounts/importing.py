"""人事以 CSV 匯入職員與系統外已用假別時數。

匯入採「全有或全無」：只要有任何一列錯誤，就列出所有錯誤並且一筆都不寫入，
人事修正檔案後重新上傳即可。
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import Sum

from .forms import generate_temp_password
from .models import Employee, EmployeeRole, Gender, Role
from .services import sync_hr_access

MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000

EMPLOYEE_HEADERS = ["員工編號", "姓名", "Email", "單位", "性別", "到職日", "年資起算日", "角色"]
EMPLOYEE_SAMPLE = [
    ["A001", "王小明", "a001@example.com", "工策會", "男", "2020-03-01", "", ""],
    ["A002", "林小美", "a002@example.com", "工策會", "女", "2018-08-01", "2016-08-01", "人事"],
]
USAGE_HEADERS = ["員工編號", "年度", "假別", "系統外已用時數", "前年保留時數"]
USAGE_SAMPLE = [
    ["A001", "2026", "休假", "24", "40"],
    ["A001", "2026", "事假", "8", ""],
    ["A002", "2026", "病假", "4", ""],
]

ROLE_BY_LABEL = {label: value for value, label in Role.choices}
ROLE_BY_LABEL.update({"管理員": Role.ADMIN, "一般職員": None})
GENDER_BY_LABEL = {"男": Gender.MALE, "女": Gender.FEMALE, "M": Gender.MALE, "F": Gender.FEMALE, "": ""}


class ImportFileError(Exception):
    """整個檔案無法讀取（編碼、欄位標題、大小）。"""


@dataclass
class ImportResult:
    errors: list[str] = field(default_factory=list)
    created: list[tuple[Employee, str]] = field(default_factory=list)  # (職員, 暫時密碼)
    updated: list[Employee] = field(default_factory=list)
    balances: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


def template_csv(headers: list[str], sample: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(sample)
    return "﻿" + buf.getvalue()


def read_rows(uploaded, headers: list[str]) -> list[tuple[int, dict]]:
    """讀取上傳檔，回傳 [(檔案列號, {欄名: 值})]。支援 UTF-8（含 BOM）與 Excel 中文版常見的 Big5。"""
    raw = uploaded.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ImportFileError("檔案超過 1MB，請分批匯入。")
    for enc in ("utf-8-sig", "cp950"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportFileError("無法辨識檔案編碼，請另存為 UTF-8 的 CSV。")
    reader = csv.DictReader(io.StringIO(text))
    found = [h.strip() for h in (reader.fieldnames or [])]
    missing = [h for h in headers if h not in found]
    if missing:
        raise ImportFileError(f"缺少欄位：{'、'.join(missing)}。請使用範本檔。")
    rows = []
    for i, row in enumerate(reader, start=2):
        clean = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
        if not any(clean.values()):
            continue
        rows.append((i, clean))
        if len(rows) > MAX_ROWS:
            raise ImportFileError(f"一次最多匯入 {MAX_ROWS} 列。")
    if not rows:
        raise ImportFileError("檔案沒有資料列。")
    return rows


def _parse_date(value: str, label: str, errors: list[str], line: int) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.replace("/", "-"))
    except ValueError:
        errors.append(f"第 {line} 列：{label}「{value}」格式錯誤，請用 YYYY-MM-DD。")
        return None


def _parse_hours(value: str, label: str, errors: list[str], line: int) -> int | None:
    if value == "":
        return 0
    try:
        hours = int(value)
    except ValueError:
        errors.append(f"第 {line} 列：{label}「{value}」須為 0 以上的整數小時。")
        return None
    if hours < 0:
        errors.append(f"第 {line} 列：{label}不可為負數。")
        return None
    return hours


def import_employees(uploaded) -> ImportResult:
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    result = ImportResult()
    rows = read_rows(uploaded, EMPLOYEE_HEADERS)
    errors = result.errors
    plans = []
    seen = set()
    protected = set(Employee.objects.filter(is_superuser=True).values_list("username", flat=True))
    for line, r in rows:
        before = len(errors)
        no, name, email = r["員工編號"], r["姓名"], r["Email"]
        if no in protected:
            errors.append(f"第 {line} 列：{no} 是系統管理員帳號，不能用匯入修改。")
        if not no:
            errors.append(f"第 {line} 列：員工編號必填。")
        elif no in seen:
            errors.append(f"第 {line} 列：員工編號 {no} 在檔案中重複。")
        seen.add(no)
        if not name:
            errors.append(f"第 {line} 列：姓名必填。")
        if not email:
            errors.append(f"第 {line} 列：Email 必填（用於寄送帳號通知）。")
        else:
            try:
                validate_email(email)
            except ValidationError:
                errors.append(f"第 {line} 列：Email「{email}」格式錯誤。")
        if r["性別"] not in GENDER_BY_LABEL:
            errors.append(f"第 {line} 列：性別請填「男」或「女」。")
        hire = _parse_date(r["到職日"], "到職日", errors, line)
        seniority = _parse_date(r["年資起算日"], "年資起算日", errors, line)
        roles = set()
        for label in filter(None, (x.strip() for x in r["角色"].replace(",", "、").split("、"))):
            if label not in ROLE_BY_LABEL:
                errors.append(
                    f"第 {line} 列：角色「{label}」不存在"
                    "（可填 人事、總幹事、副總、管理員，空白為一般職員）。"
                )
            elif ROLE_BY_LABEL[label]:
                roles.add(ROLE_BY_LABEL[label])
        if len(errors) == before:
            plans.append(
                {
                    "no": no,
                    "fields": {
                        "name": name,
                        "email": email,
                        "department": r["單位"] or "工策會",
                        "gender": GENDER_BY_LABEL[r["性別"]],
                        "hire_date": hire,
                        "seniority_start_date": seniority,
                    },
                    "roles": roles,
                }
            )
    if errors:
        return result

    with transaction.atomic():
        for p in plans:
            emp = Employee.objects.filter(username=p["no"]).first()
            if emp is None:
                temp = generate_temp_password()
                emp = Employee(username=p["no"], must_change_password=True, **p["fields"])
                emp.set_password(temp)
                emp.save()
                result.created.append((emp, temp))
            else:
                for k, v in p["fields"].items():
                    setattr(emp, k, v)
                emp.save()
                result.updated.append(emp)
            EmployeeRole.objects.filter(employee=emp).exclude(role__in=p["roles"]).delete()
            for role in p["roles"] - set(emp.roles.values_list("role", flat=True)):
                EmployeeRole.objects.create(employee=emp, role=role)
            emp.__dict__.pop("_role_cache", None)
            sync_hr_access(emp)
    return result


def import_usage(uploaded) -> ImportResult:
    from apps.leave.models import BalanceReservation, LeaveType, RequestStatus
    from apps.leave.services import ensure_balances

    result = ImportResult()
    rows = read_rows(uploaded, USAGE_HEADERS)
    errors = result.errors
    types = {}
    for lt in LeaveType.objects.filter(is_active=True):
        types[lt.name] = types[lt.code] = lt
    employees = {e.username: e for e in Employee.objects.filter(is_active=True)}
    plans = []
    seen = set()
    for line, r in rows:
        before = len(errors)
        emp = employees.get(r["員工編號"])
        if emp is None:
            errors.append(f"第 {line} 列：找不到員工編號「{r['員工編號']}」，請先匯入職員。")
        try:
            year = int(r["年度"])
            if not 2000 <= year <= 2100:
                raise ValueError
        except ValueError:
            errors.append(f"第 {line} 列：年度「{r['年度']}」須為西元年，例如 2026。")
            year = None
        lt = types.get(r["假別"])
        if lt is None:
            errors.append(f"第 {line} 列：假別「{r['假別']}」不存在。")
        elif not lt.has_yearly_balance:
            errors.append(f"第 {line} 列：{lt.name}不是年度額度假別，不需匯入。")
        used = _parse_hours(r["系統外已用時數"], "系統外已用時數", errors, line)
        carried = _parse_hours(r["前年保留時數"], "前年保留時數", errors, line)
        if carried and lt is not None and lt.code != "annual":
            errors.append(f"第 {line} 列：只有休假可以填前年保留時數。")
        key = (r["員工編號"], year, lt.code if lt else None)
        if key in seen:
            errors.append(f"第 {line} 列：同一人同年度同假別重複。")
        seen.add(key)
        if len(errors) == before:
            plans.append((line, emp, year, lt, used, carried, r["前年保留時數"] != ""))
    if errors:
        return result

    with transaction.atomic():
        for line, emp, year, lt, used, carried, set_carried in plans:
            bal = ensure_balances(emp, year)[lt.code]
            in_system = (
                BalanceReservation.objects.filter(
                    balance=bal, request__status=RequestStatus.APPROVED
                ).aggregate(s=Sum("hours"))["s"]
                or 0
            )
            bal.used_hours = used + in_system
            if set_carried:
                bal.carried_over_hours = carried
            if bal.used_hours + bal.reserved_hours > bal.total_hours:
                errors.append(
                    f"第 {line} 列：{emp.name} {year} 年{lt.name}已用 {bal.used_hours} 小時"
                    f"（含系統內已核准 {in_system}）加簽核中 {bal.reserved_hours} 小時，"
                    f"超過額度 {bal.total_hours} 小時。"
                )
                continue
            bal.save(update_fields=["used_hours", "carried_over_hours", "updated_at"])
            result.balances += 1
        if errors:
            transaction.set_rollback(True)
            result.balances = 0
    return result
