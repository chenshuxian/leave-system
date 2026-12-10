from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from apps.calendar.worktime import format_hours

from .services import balance_rows


@login_required
def my_balances(request):
    year = timezone.localdate().year
    rows = balance_rows(request.user, year)
    for row in rows:
        for key in ("balance", "shared"):
            bal = row[key]
            row[f"{key}_text"] = format_hours(bal.remaining_hours) if bal else None
    return render(request, "leave/my_balances.html", {"rows": rows, "year": year})
