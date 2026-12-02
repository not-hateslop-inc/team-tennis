from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import FinanceRecord, RecruitingRecord, ReviewEvent
from .roles import Role, get_role, workspace_required
from .views import api_error, unauthenticated


def finance_records_for(role):
    records = FinanceRecord.objects.all()
    if role in {Role.CEO, Role.FINANCE}:
        return records
    if role in {Role.EDUCATION, Role.OPERATIONS}:
        return records.filter(department=role)
    return records.none()


def can_view_hiring(role):
    return role in {Role.CEO, Role.OPERATIONS}


@never_cache
@workspace_required
@require_safe
def finance_list(request):
    role = request.workspace_role
    records = finance_records_for(role).select_related('event').order_by('-as_of', 'id')
    return render(request, 'reviews/protected_records.html', {
        'title': '재무 기록',
        'scope': '전체 부서' if role in {Role.CEO, Role.FINANCE} else '소속 부서',
        'records': records,
        'finance': True,
    })


@never_cache
@workspace_required
@require_safe
def finance_detail(request, record_id):
    records = finance_records_for(request.workspace_role).select_related('event')
    record = get_object_or_404(records, pk=record_id)
    return render(request, 'reviews/protected_record.html', {
        'title': '재무 기록',
        'record': record,
        'finance': True,
    })


@never_cache
@workspace_required
@require_safe
def hiring_list(request):
    if not can_view_hiring(request.workspace_role):
        return HttpResponseForbidden('채용 기록에 접근할 수 없습니다.')
    return render(request, 'reviews/protected_records.html', {
        'title': '채용 기록',
        'records': RecruitingRecord.objects.order_by('-as_of', 'id'),
    })


@never_cache
@workspace_required
@require_safe
def hiring_detail(request, record_id):
    records = RecruitingRecord.objects.all()
    if not can_view_hiring(request.workspace_role):
        records = records.none()
    record = get_object_or_404(records, pk=record_id)
    return render(request, 'reviews/protected_record.html', {
        'title': '채용 기록',
        'record': record,
    })


@never_cache
def finance_api(request, event_id):
    if not request.user.is_authenticated:
        return unauthenticated()
    role = get_role(request.user)
    if role is None:
        return api_error(403, 'forbidden', '역할이 지정된 계정만 접근할 수 있습니다.')
    if request.method not in {'GET', 'HEAD'}:
        return api_error(405, 'method_not_allowed', '조회는 GET으로 요청하세요.', allow='GET, HEAD')
    if not ReviewEvent.objects.filter(pk=event_id).exists():
        return api_error(404, 'not_found', '행사를 찾을 수 없습니다.')

    records = finance_records_for(role).filter(event_id=event_id).order_by('id')
    fields = (
        'id', 'event_id', 'department', 'amount_krw', 'status', 'as_of',
        'budget_id', 'source_type', 'source_reference',
    )
    return JsonResponse({'data': list(records.values(*fields))})


urlpatterns = [
    path('workspace/finance/', finance_list, name='finance-list'),
    path('workspace/finance/<slug:record_id>/', finance_detail, name='finance-detail'),
    path('workspace/hiring/', hiring_list, name='hiring-list'),
    path('workspace/hiring/<slug:record_id>/', hiring_detail, name='hiring-detail'),
    path('api/v1/events/<slug:event_id>/finance/', finance_api, name='finance-api'),
]
