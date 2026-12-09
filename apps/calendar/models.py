from django.db import models


class Holiday(models.Model):
    """行事曆例外日：國定假日（放假）或補班日（週末上班）。"""

    date = models.DateField("日期", unique=True)
    name = models.CharField("名稱", max_length=50)
    is_day_off = models.BooleanField(
        "放假", default=True, help_text="勾選為放假日；不勾選代表補班日（週末要上班）。"
    )

    class Meta:
        verbose_name = "行事曆例外日"
        verbose_name_plural = "行事曆例外日"
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} {self.name}（{'放假' if self.is_day_off else '補班'}）"
