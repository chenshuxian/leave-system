"""預載《公務人員請假規則》（114-09-18 修正）假別。人事之後可在後台調整。"""

from django.db import migrations

D = 8  # 1 日 = 8 小時

LEAVE_TYPES = [
    # code, name, quota_kind, quota_hours, parent, hourly, skip_non_workdays, gender, proof, threshold, not_refuse, desc
    ("personal", "事假", "annual", 7 * D, None, True, True, "", "none", None, False,
     "每年 7 日；家庭照顧假、身心調適假併入計算。超過須扣俸，並應先請畢休假與補休。"),
    ("family_care", "家庭照顧假", "annual", 7 * D, "personal", True, True, "", "none", None, True,
     "每年 7 日，併入事假計算。"),
    ("mental_health", "身心調適假", "annual", 3 * D, "personal", True, True, "", "none", None, True,
     "每年 3 日，併入事假計算（114 年新增）。"),
    ("sick", "病假", "annual", 28 * D, None, True, True, "", "over_hours", 2 * D, False,
     "每年 28 日；2 日以上須附醫療機構或醫師證明。"),
    ("menstrual", "生理假", "monthly", 1 * D, None, True, True, "F", "none", None, True,
     "每月 1 日；全年 3 日內不併入病假，超過併入病假。"),
    ("extended_sick", "延長病假", "per_event", None, None, False, False, "", "always", None, False,
     "重大傷病或安胎，其他假別請畢後申請；二年內合計不超過一年。例假日不扣除。"),
    ("marriage", "婚假", "per_event", 14 * D, None, True, True, "", "none", None, False,
     "14 日，應於結婚前 10 日起 3 個月內請畢。"),
    ("prenatal", "產前假", "per_event", 8 * D, None, True, True, "F", "none", None, True,
     "8 日，可分次請，不得保留至分娩後。"),
    ("maternity", "娩假", "per_event", 42 * D, None, False, True, "F", "always", None, True,
     "42 日，應一次請畢；分娩前可先請最多 12 日。"),
    ("miscarriage", "流產假", "per_event", None, None, False, True, "F", "always", None, True,
     "懷孕滿 20 週 42 日；12 至 20 週 21 日；未滿 12 週 14 日。應一次請畢。"),
    ("paternity", "陪產檢及陪產假", "per_event", 7 * D, None, True, True, "", "always", None, True,
     "7 日；陪產假應於配偶分娩或流產前後合計 15 日內請畢。"),
    ("bereavement", "喪假", "per_event", None, None, True, True, "", "none", None, False,
     "父母、配偶 15 日；繼父母、配偶之父母、子女 10 日；曾祖父母、祖父母、配偶之祖父母、"
     "配偶之繼父母、兄弟姊妹 5 日。死亡日起 100 日內請畢，可分次。"),
    ("organ_donation", "捐贈骨髓或器官假", "as_needed", None, None, False, True, "", "always", None, False,
     "視實際需要給假，由人事核定。"),
    ("annual", "休假", "seniority", None, None, True, True, "", "none", None, False,
     "依年資：滿 1 年 7 日、滿 3 年 14 日、滿 6 年 21 日、滿 9 年 28 日、滿 14 年 30 日。"),
    ("official", "公假", "as_needed", None, None, True, True, "", "none", None, False,
     "第 4 條所列事由，期間視需要核給。"),
]


def seed(apps, schema_editor):
    LeaveType = apps.get_model("leave", "LeaveType")
    by_code = {}
    for order, row in enumerate(LEAVE_TYPES, start=1):
        code, name, kind, quota, parent, hourly, skip, gender, proof, threshold, not_refuse, desc = row
        by_code[code] = LeaveType.objects.create(
            code=code,
            name=name,
            quota_kind=kind,
            quota_hours=quota,
            parent=by_code.get(parent),
            allow_hourly=hourly,
            skip_non_workdays=skip,
            gender=gender,
            proof_rule=proof,
            proof_threshold_hours=threshold,
            must_not_refuse=not_refuse,
            description=desc,
            sort_order=order * 10,
        )


def unseed(apps, schema_editor):
    apps.get_model("leave", "LeaveType").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("leave", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
