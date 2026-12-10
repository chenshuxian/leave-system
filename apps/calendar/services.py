from datetime import date

from .models import Holiday
from .worktime import WorkCalendar


def load_calendar(start: date, end: date) -> WorkCalendar:
    """從資料庫讀出期間內的放假日與補班日。"""
    rows = Holiday.objects.filter(date__range=(start, end)).values_list("date", "is_day_off")
    return WorkCalendar.build(
        day_offs=[d for d, off in rows if off],
        make_up_workdays=[d for d, off in rows if not off],
    )
