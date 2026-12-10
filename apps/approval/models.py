from django.conf import settings
from django.db import models


class Stage(models.TextChoices):
    APPLICANT = "applicant", "申請人"
    SUBSTITUTE = "substitute", "代理人核定"
    HR = "hr", "人事確認"
    DIRECTOR = "director", "總幹事核可"


class Action(models.TextChoices):
    SUBMIT = "submit", "送出"
    APPROVE = "approve", "核可"
    REJECT = "reject", "退回"
    WITHDRAW = "withdraw", "撤回"


class ApprovalStep(models.Model):
    """簽核紀錄：只能新增，不能修改或刪除。"""

    request = models.ForeignKey("leave.LeaveRequest", on_delete=models.CASCADE, related_name="steps")
    stage = models.CharField("關卡", max_length=20, choices=Stage.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="簽核人")
    action = models.CharField("動作", max_length=20, choices=Action.choices)
    comment = models.TextField("意見", blank=True)
    on_behalf = models.BooleanField("副總代簽", default=False)
    created_at = models.DateTimeField("時間", auto_now_add=True)

    class Meta:
        verbose_name = "簽核紀錄"
        verbose_name_plural = "簽核紀錄"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.request} {self.get_stage_display()} {self.get_action_display()}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("簽核紀錄不可修改。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("簽核紀錄不可刪除。")
