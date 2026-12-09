from django.conf import settings
from django.db import models


class QuotaKind(models.TextChoices):
    ANNUAL = "annual", "每年固定額度"
    SENIORITY = "seniority", "依年資（休假）"
    MONTHLY = "monthly", "每月額度"
    PER_EVENT = "per_event", "每次事由"
    AS_NEEDED = "as_needed", "視需要核給"


class ProofRule(models.TextChoices):
    NONE = "none", "不需"
    ALWAYS = "always", "一律需附"
    OVER_HOURS = "over_hours", "超過門檻需附"


class LeaveType(models.Model):
    """假別設定。數值依《公務人員請假規則》預載，人事可在後台調整，修法時不必改程式。"""

    code = models.SlugField("代碼", max_length=30, unique=True)
    name = models.CharField("名稱", max_length=30)
    quota_kind = models.CharField("額度方式", max_length=20, choices=QuotaKind.choices)
    quota_hours = models.PositiveIntegerField(
        "額度（小時）", null=True, blank=True, help_text="每年、每月或每次的額度；依年資或視需要者留空。"
    )
    parent = models.ForeignKey(
        "self",
        verbose_name="併入假別",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
        help_text="例如家庭照顧假併入事假計算：兩者共用事假的額度。",
    )
    allow_hourly = models.BooleanField("可以時計", default=True)
    skip_non_workdays = models.BooleanField(
        "扣除例假日", default=True, help_text="取消勾選代表例假日與國定假日也算入（例如延長病假）。"
    )
    gender = models.CharField(
        "限定性別", max_length=1, blank=True, choices=[("F", "女"), ("M", "男")], help_text="留空代表不限。"
    )
    proof_rule = models.CharField(
        "證明文件", max_length=20, choices=ProofRule.choices, default=ProofRule.NONE
    )
    proof_threshold_hours = models.PositiveIntegerField(
        "證明門檻（小時）", null=True, blank=True, help_text="達到這個時數（含）以上須附證明。"
    )
    must_not_refuse = models.BooleanField("機關不得拒絕", default=False)
    description = models.TextField("規則說明", blank=True)
    sort_order = models.PositiveIntegerField("排序", default=0)
    is_active = models.BooleanField("啟用", default=True)

    class Meta:
        verbose_name = "假別"
        verbose_name_plural = "假別"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name

    @property
    def has_yearly_balance(self) -> bool:
        return self.quota_kind in (QuotaKind.ANNUAL, QuotaKind.SENIORITY)

    @property
    def balance_type(self) -> "LeaveType":
        """實際扣額度的假別：併入其他假別者扣上層假別。"""
        return self.parent or self


class LeaveBalance(models.Model):
    """某職員某年度某假別的額度與使用情形（小時）。"""

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leave_balances", verbose_name="職員"
    )
    year = models.PositiveIntegerField("年度")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, verbose_name="假別")
    quota_hours = models.PositiveIntegerField("額度（小時）", default=0)
    carried_over_hours = models.PositiveIntegerField("前年保留（小時）", default=0)
    used_hours = models.PositiveIntegerField("已用（小時）", default=0)
    reserved_hours = models.PositiveIntegerField("簽核中（小時）", default=0)
    manual_override = models.BooleanField(
        "人事手動設定額度", default=False, help_text="勾選後系統不再依規則自動重算額度。"
    )
    updated_at = models.DateTimeField("更新時間", auto_now=True)

    class Meta:
        verbose_name = "假別餘額"
        verbose_name_plural = "假別餘額"
        ordering = ["employee", "year", "leave_type__sort_order"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "year", "leave_type"], name="unique_balance_per_year")
        ]

    def __str__(self):
        return f"{self.employee} {self.year} {self.leave_type}"

    @property
    def total_hours(self) -> int:
        return self.quota_hours + self.carried_over_hours

    @property
    def remaining_hours(self) -> int:
        return self.total_hours - self.used_hours - self.reserved_hours
