from django.contrib.auth.models import Group, Permission

from .models import Role

HR_GROUP_NAME = "人事"
# 人事在後台可維護的資料：假別、假別餘額、行事曆
HR_PERMISSIONS = [
    ("leave", "view_leavetype"),
    ("leave", "change_leavetype"),
    ("leave", "view_leavebalance"),
    ("leave", "add_leavebalance"),
    ("leave", "change_leavebalance"),
    ("workcalendar", "view_holiday"),
    ("workcalendar", "add_holiday"),
    ("workcalendar", "change_holiday"),
    ("workcalendar", "delete_holiday"),
]


def hr_group() -> Group:
    group, _ = Group.objects.get_or_create(name=HR_GROUP_NAME)
    perms = Permission.objects.filter(
        content_type__app_label__in={a for a, _ in HR_PERMISSIONS},
        codename__in={c for _, c in HR_PERMISSIONS},
    )
    group.permissions.set(perms)
    return group


def sync_hr_access(employee) -> None:
    """具人事角色者可進入後台並屬於人事群組；移除角色時一併收回（超級使用者不動）。"""
    if employee.is_superuser:
        return
    is_hr = employee.roles.filter(role=Role.HR).exists()
    group = hr_group()
    if is_hr:
        employee.groups.add(group)
    else:
        employee.groups.remove(group)
    if employee.is_staff != is_hr:
        employee.is_staff = is_hr
        employee.save(update_fields=["is_staff"])
