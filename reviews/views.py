import json

from django.contrib import messages
from django.core.exceptions import RequestDataTooBig
from django.db import transaction
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from .demo_data import DEMO_EVENT_ID
from .models import Document, EventDocument, ReviewAction, ReviewEvent
from .roles import get_role, workspace_required


REVIEW_FIELD = 'review_status'
INVALID_STATUS = '미검토, 확인 또는 제외를 선택하세요.'
OPERATIONS_SOURCE = 'https://familiar-candle-806.notion.site/3fbe2be5abd18247aa00814c2b3c9da3'


def selected_department(request):
    department = request.GET.get('department', '')
    return department if department in Document.Department.values else ''


def event_documents(event_id, *, verified_only=True):
    links = EventDocument.objects.filter(event_id=event_id).select_related('document')
    if verified_only:
        links = links.filter(relation=EventDocument.Relation.VERIFIED)
    return links.order_by('document__department', 'document__document_date', 'document_id')


def event_actions(event_id):
    return (
        ReviewAction.objects.filter(event_id=event_id)
        .select_related('assignee', 'evidence__document')
        .order_by('id')
    )


def review_scope(actions, user, role):
    return actions.filter(assignee=user, assignee_role__in=('', role))


def serialize_action(action):
    source = action.source_document
    return {
        'id': action.pk,
        'event_id': action.event_id,
        'description': action.description,
        'assignee_id': action.assignee_id,
        'source_document_id': source.pk if source else None,
        'source_excerpt': action.source_excerpt if source else None,
        'review_status': action.review_status,
    }


def api_error(status, code, message, *, allow=None):
    response = JsonResponse({'error': {'code': code, 'message': message}}, status=status)
    if allow:
        response['Allow'] = allow
    return response


def unauthenticated():
    return api_error(401, 'unauthenticated', '로그인이 필요합니다.')


@never_cache
def csrf_failure(request, reason=''):
    match = request.resolver_match
    if match and match.view_name in {'reviews:action-list', 'reviews:action-update', 'finance-api'}:
        if not request.user.is_authenticated:
            return unauthenticated()
        return api_error(403, 'forbidden', 'CSRF 검증에 실패했습니다.')
    return default_csrf_failure(request, reason=reason)


@never_cache
@workspace_required
@require_safe
def event_review(request, event_id):
    event = get_object_or_404(ReviewEvent, pk=event_id)
    action_records = event_actions(event_id)
    actions = list(action_records)
    department = selected_department(request)
    links = event_documents(event_id, verified_only=False)
    if department:
        links = links.filter(document__department=department)
    links = list(links)

    return render(request, 'reviews/event.html', {
        'event': event,
        'department': department,
        'departments': Document.Department.choices,
        'operations_source': OPERATIONS_SOURCE,
        'show_operations_source': event_id == DEMO_EVENT_ID and department != Document.Department.EDUCATION and not any(
            link.document.department == Document.Department.OPERATIONS for link in links
        ),
        'verified_links': [link for link in links if link.relation == EventDocument.Relation.VERIFIED],
        'candidate_links': [link for link in links if link.relation == EventDocument.Relation.CANDIDATE],
        'actions': actions,
        'editable_action_ids': set(review_scope(action_records, request.user, request.workspace_role).values_list('pk', flat=True)),
        'statuses': ReviewAction.Status.choices,
        'unreviewed_count': sum(action.review_status == ReviewAction.Status.UNREVIEWED for action in actions),
        'confirmed_count': sum(action.review_status == ReviewAction.Status.CONFIRMED for action in actions),
    })


@never_cache
@workspace_required
@require_safe
def document_detail(request, event_id, link_id):
    link = get_object_or_404(event_documents(event_id, verified_only=False).select_related('event'), pk=link_id)
    return render(request, 'reviews/document_detail.html', {
        'event': link.event,
        'event_document': link,
        'document': link.document,
        'department': selected_department(request),
    })


@transaction.atomic
def save_review(actions, action_id, user, role, status):
    target = review_scope(actions, user, role).filter(pk=action_id)
    if target.update(review_status=status):
        return target.get(), True
    return None, actions.filter(pk=action_id).exists()


@never_cache
@workspace_required
@require_POST
def review_form(request, event_id, action_id):
    status = request.POST.get(REVIEW_FIELD)
    if status not in ReviewAction.Status.values:
        messages.error(request, INVALID_STATUS)
    else:
        action, exists = save_review(event_actions(event_id), action_id, request.user, request.workspace_role, status)
        if not exists:
            raise Http404
        if action is None:
            return HttpResponseForbidden('지정된 담당자만 검토 상태를 변경할 수 있습니다.')
        messages.success(request, '검토 상태를 저장했습니다.')

    url = reverse('reviews:event-review', kwargs={'event_id': event_id})
    return redirect(f'{url}#action-{action_id}')


@never_cache
def action_list(request, event_id):
    if not request.user.is_authenticated:
        return unauthenticated()
    if get_role(request.user) is None:
        return api_error(403, 'forbidden', '업무 공간 접근 권한이 없습니다.')
    if request.method not in {'GET', 'HEAD'}:
        return api_error(405, 'method_not_allowed', '조회는 GET으로 요청하세요.', allow='GET, HEAD')
    if not ReviewEvent.objects.filter(pk=event_id).exists():
        return api_error(404, 'not_found', '행사를 찾을 수 없습니다.')
    return JsonResponse({'data': [serialize_action(action) for action in event_actions(event_id)]})


@never_cache
def action_update(request, action_id):
    if not request.user.is_authenticated:
        return unauthenticated()
    role = get_role(request.user)
    if role is None:
        return api_error(403, 'forbidden', '업무 공간 접근 권한이 없습니다.')
    if request.method != 'PATCH':
        return api_error(405, 'method_not_allowed', '상태 변경은 PATCH로 요청하세요.', allow='PATCH')

    payload = None
    if request.content_type == 'application/json':
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except (ValueError, RecursionError, RequestDataTooBig):
            pass
    if not isinstance(payload, dict) or payload.keys() != {REVIEW_FIELD}:
        return api_error(400, 'invalid_request', 'review_status만 JSON 객체에 입력하세요.')
    if payload[REVIEW_FIELD] not in ReviewAction.Status.values:
        return api_error(400, 'invalid_request', INVALID_STATUS)

    actions = ReviewAction.objects.select_related('evidence__document')
    action, exists = save_review(actions, action_id, request.user, role, payload[REVIEW_FIELD])
    if not exists:
        return api_error(404, 'not_found', '확인 사항을 찾을 수 없습니다.')
    if action is None:
        return api_error(403, 'forbidden', '지정된 담당자만 검토 상태를 변경할 수 있습니다.')
    return JsonResponse({'data': serialize_action(action)})
