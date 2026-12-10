"""載入內建的國定假日（115、116 年）。可重複執行，已存在的日期會更新名稱。

    python manage.py load_holidays
"""

from django.core.management.base import BaseCommand

from apps.calendar.holidays_tw import HOLIDAYS, load_holidays


class Command(BaseCommand):
    help = "載入內建的國定假日"

    def handle(self, *args, **options):
        n = load_holidays()
        years = "、".join(str(y) for y in sorted(HOLIDAYS))
        self.stdout.write(self.style.SUCCESS(f"已寫入或更新 {n} 筆國定假日（{years} 年）。"))
