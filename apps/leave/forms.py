from django import forms
from django.contrib.auth import get_user_model

from .models import BereavementRelation, LeaveType


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            return []
        if isinstance(data, list | tuple):
            return [super(MultipleFileField, self).clean(d, initial) for d in data]
        return [super().clean(data, initial)]


DT_WIDGET = forms.DateTimeInput(attrs={"type": "datetime-local", "step": 1800}, format="%Y-%m-%dT%H:%M")


class LeaveApplicationForm(forms.Form):
    leave_type = forms.ModelChoiceField(label="假別", queryset=LeaveType.objects.none(), empty_label="請選擇")
    start = forms.DateTimeField(label="開始時間", widget=DT_WIDGET, input_formats=["%Y-%m-%dT%H:%M"])
    end = forms.DateTimeField(label="結束時間", widget=DT_WIDGET, input_formats=["%Y-%m-%dT%H:%M"])
    substitute = forms.ModelChoiceField(label="代理人", queryset=None, empty_label="請選擇")
    event_date = forms.DateField(
        label="事由日期",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="婚假填結婚日；喪假填死亡日；產前假、娩假、陪產假填預產期或分娩日；流產假填流產日。",
    )
    relation = forms.ChoiceField(
        label="喪假親屬", required=False, choices=[("", "（喪假才需選擇）"), *BereavementRelation.choices]
    )
    pregnancy_weeks = forms.IntegerField(
        label="懷孕週數", required=False, min_value=1, max_value=45, help_text="流產假才需填寫。"
    )
    reason = forms.CharField(label="事由", widget=forms.Textarea(attrs={"rows": 3}), max_length=500)
    attachments = MultipleFileField(
        label="證明文件", required=False, help_text="PDF、JPG、PNG，每個檔案 10 MB 以內，可多選。"
    )

    def __init__(self, *args, applicant, leave_types, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["leave_type"].queryset = LeaveType.objects.filter(pk__in=[lt.pk for lt in leave_types])
        self.fields["substitute"].queryset = (
            get_user_model().objects.filter(is_active=True).exclude(pk=applicant.pk).order_by("username")
        )
        self.fields["substitute"].label_from_instance = lambda e: f"{e.name}（{e.department or e.username}）"
