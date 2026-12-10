from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """限定具備任一指定角色的已登入職員。"""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not (user.is_superuser or any(user.has_role(r) for r in roles)):
                raise PermissionDenied("您沒有使用此功能的權限。")
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
