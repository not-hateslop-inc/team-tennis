from functools import wraps

from django.contrib.auth.decorators import login_required
from django.db import models
from django.http import HttpResponseForbidden


class Role(models.TextChoices):
    CEO = 'ceo', 'CEO'
    EDUCATION = 'education', '교육·지식관리부'
    FINANCE = 'finance', '재무·회계부'
    OPERATIONS = 'operations', '운영·기획부'


def get_role(user):
    if not user.is_authenticated or not user.is_active:
        return None
    roles = list(user.groups.filter(name__in=Role.values).values_list('name', flat=True)[:2])
    return Role(roles[0]) if len(roles) == 1 else None


def workspace_required(view):
    @login_required
    @wraps(view)
    def role_checked(request, *args, **kwargs):
        request.workspace_role = get_role(request.user)
        if request.workspace_role is None:
            return HttpResponseForbidden('업무 공간을 열려면 관리자가 부서 역할을 지정해야 합니다.')
        return view(request, *args, **kwargs)

    return role_checked
