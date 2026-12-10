from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """帳號被標記須改密碼時，除改密碼與登出外一律導向改密碼頁。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.must_change_password:
            allowed = {reverse("accounts:password_change"), reverse("accounts:logout")}
            if request.path not in allowed and not request.path.startswith("/static/"):
                return redirect("accounts:password_change")
        return self.get_response(request)
