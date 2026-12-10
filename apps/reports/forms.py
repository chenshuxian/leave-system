from django import forms
from django.contrib.auth import get_user_model

from apps.leave.models import LeaveType, RequestStatus


class RequestFilterForm(forms.Form):
    date_from = forms.DateField(
        label="期間起", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    date_to = forms.DateField(label="期間迄", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    employee = forms.ModelChoiceField(label="人員", queryset=None, required=False, empty_label="全部")
    leave_type = forms.ModelChoiceField(
        label="假別", queryset=LeaveType.objects.all(), required=False, empty_label="全部"
    )
    status = forms.ChoiceField(label="狀態", required=False, choices=[("", "全部"), *RequestStatus.choices])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = get_user_model().objects.order_by("username")
        self.fields["employee"].label_from_instance = lambda e: f"{e.username} {e.name}"

    def clean(self):
        data = super().clean()
        if data.get("date_from") and data.get("date_to") and data["date_from"] > data["date_to"]:
            raise forms.ValidationError("期間起不能晚於期間迄。")
        return data

    def apply(self, qs):
        d = self.cleaned_data
        if d.get("date_from"):
            qs = qs.filter(end__date__gte=d["date_from"])
        if d.get("date_to"):
            qs = qs.filter(start__date__lte=d["date_to"])
        if d.get("employee"):
            qs = qs.filter(applicant=d["employee"])
        if d.get("leave_type"):
            qs = qs.filter(leave_type=d["leave_type"])
        if d.get("status"):
            qs = qs.filter(status=d["status"])
        return qs
