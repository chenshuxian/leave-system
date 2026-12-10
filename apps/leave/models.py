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


class BereavementRelation(models.TextChoices):
    PARENT_SPOUSE = "parent_spouse", "父母、配偶（15 日）"
    STEP_PARENT_CHILD = "step_parent_child", "繼父母、配偶之父母、子女（10 日）"
    GRANDPARENT_SIBLING = (
        "grandparent_sibling",
        "曾祖父母、祖父母、配偶之祖父母、配偶之繼父母、兄弟姊妹（5 日）",
    )


BEREAVEMENT_DAYS = {
    BereavementRelation.PARENT_SPOUSE: 15,
    BereavementRelation.STEP_PARENT_CHILD: 10,
    BereavementRelation.GRANDPARENT_SIBLING: 5,
}


class RequestStatus(models.TextChoices):
    PENDING_SUBSTITUTE = "pending_substitute", "待代理人核定"
    PENDING_HR = "pending_hr", "待人事確認"
    PENDING_DIRECTOR = "pending_director", "待總幹事核可"
    APPROVED = "approved", "已核准"
    REJECTED = "rejected", "已退回"
    WITHDRAWN = "withdrawn", "已撤回"


ACTIVE_STATUSES = (
    RequestStatus.PENDING_SUBSTITUTE,
    RequestStatus.PENDING_HR,
    RequestStatus.PENDING_DIRECTOR,
    RequestStatus.APPROVED,
)
PENDING_STATUSES = ACTIVE_STATUSES[:3]


class LeaveRequestQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status__in=ACTIVE_STATUSES)

    def overlapping(self, start, end):
        return self.filter(start__lt=end, end__gt=start)


class LeaveRequest(models.Model):
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="leave_requests",
        verbose_name="申請人",
    )
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, verbose_name="假別")
    start = models.DateTimeField("開始")
    end = models.DateTimeField("結束")
    hours = models.PositiveIntegerField("時數")
    reason = models.TextField("事由")
    substitute = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="substitute_requests",
        verbose_name="代理人",
    )
    event_date = models.DateField(
        "事由日期",
        null=True,
        blank=True,
        help_text="婚假填結婚日、喪假填死亡日、產前／娩假／陪產假填預產期或分娩日。",
    )
    relation = models.CharField("喪假親屬", max_length=30, blank=True, choices=BereavementRelation.choices)
    pregnancy_weeks = models.PositiveIntegerField("懷孕週數", null=True, blank=True)
    status = models.CharField("狀態", max_length=30, choices=RequestStatus.choices)
    created_at = models.DateTimeField("建立時間", auto_now_add=True)
    submitted_at = models.DateTimeField("送出時間", null=True, blank=True)

    objects = LeaveRequestQuerySet.as_manager()

    class Meta:
        verbose_name = "假單"
        verbose_name_plural = "假單"
        ordering = ["-start"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end__gt=models.F("start")), name="end_after_start")
        ]

    def __str__(self):
        return f"{self.applicant.name} {self.leave_type.name} {self.start:%Y-%m-%d}"

    @property
    def balance_year(self) -> int:
        from django.utils import timezone

        return timezone.localtime(self.start).year


def attachment_path(instance, filename):
    import uuid
    from pathlib import Path

    ext = Path(filename).suffix.lower()
    return f"leave_attachments/{instance.request_id}/{uuid.uuid4().hex}{ext}"


class Attachment(models.Model):
    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField("檔案", upload_to=attachment_path)
    original_name = models.CharField("原始檔名", max_length=200)
    uploaded_at = models.DateTimeField("上傳時間", auto_now_add=True)

    class Meta:
        verbose_name = "附件"
        verbose_name_plural = "附件"

    def __str__(self):
        return self.original_name


class BalanceReservation(models.Model):
    """假單對某一年度餘額保留或扣用的時數，核准、退回、撤回時據此轉為已用或釋放。"""

    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="reservations")
    balance = models.ForeignKey(LeaveBalance, on_delete=models.PROTECT, related_name="reservations")
    hours = models.PositiveIntegerField("時數")

    class Meta:
        verbose_name = "額度保留"
        verbose_name_plural = "額度保留"

    def __str__(self):
        return f"{self.request} → {self.balance.leave_type}：{self.hours} 小時"
