def nav(request):
    """頁首導覽列用：目前登入者的待辦數量。"""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated) or getattr(user, "must_change_password", False):
        return {}
    from apps.approval.workflow import pending_for

    return {"nav_pending_count": pending_for(user).count()}
