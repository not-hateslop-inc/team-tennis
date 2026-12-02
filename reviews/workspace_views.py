from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import ReviewEvent
from .protected_views import can_view_hiring
from .roles import Role, get_role


FINANCE_SCOPES = {
    Role.CEO: '전사 재무 기록',
    Role.FINANCE: '전사 재무 기록',
    Role.EDUCATION: '교육·지식관리부 재무 기록',
    Role.OPERATIONS: '운영·기획부 재무 기록',
}


@never_cache
@require_safe
def home(request):
    return render(request, 'reviews/home.html')


@never_cache
@login_required
@require_safe
def workspace(request):
    role = get_role(request.user)
    return render(request, 'reviews/workspace.html', {
        'role': role,
        'role_label': role.label if role else '',
        'events': ReviewEvent.objects.order_by('id') if role else (),
        'finance_scope': FINANCE_SCOPES.get(role, ''),
        'can_view_hiring': can_view_hiring(role),
    })
