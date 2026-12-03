import json
from collections import defaultdict
from functools import wraps

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, OuterRef, Subquery, Case, When, F, DateField, Value
from django.db.models.functions import Cast, Trim
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .document_reading import DocumentReader, safe_external
from .finance_balance import balance_summaries
from .models import ActionItem, Department, Event, RecruitmentRecord
from .permissions import actions_for, can_review, can_view_recruitment, documents_for, finance_for, role_for, accounting_rows_for


def error(code, message, status):
    return JsonResponse({'error': {'code': code, 'message': message}}, status=status)


def csrf_failure(request, reason=''):
    if request.path.startswith('/api/'):
        return error('forbidden', 'CSRF 검증에 실패했습니다.', 403)
    return HttpResponseForbidden('CSRF 검증에 실패했습니다.')


def access(*methods, api=False):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                if api:
                    return error('unauthenticated', '로그인이 필요합니다.', 401)
                return redirect(f'/accounts/login/?next={request.path}')
            if not role_for(request.user):
                return error('forbidden', '역할 승인이 필요합니다.', 403) if api else render(request, 'core/approval_required.html', status=403)
            if request.method not in methods:
                response = error('method_not_allowed', '허용되지 않은 메서드입니다.', 405)
                response['Allow'] = ', '.join(methods)
                return response
            try:
                return view(request, *args, **kwargs)
            except Http404:
                if api:
                    return error('not_found', '대상을 찾을 수 없습니다.', 404)
                raise
        return wrapped
    return decorate


def source_fields(record):
    return {field: getattr(record, field) for field in ('status', 'source_url', 'source_reference', 'as_of')}


def event_data(event):
    return dict(id=event.pk, title=event.title, event_date=event.event_date, **source_fields(event))


def document_data(document):
    return dict(id=document.pk, title=document.title, department=document.department,
                document_date=document.document_date, **source_fields(document))


def action_data(action):
    fields = ('id', 'event_id', 'description', 'assignee_id', 'source_document_id', 'source_excerpt', 'review_status')
    return {field: getattr(action, field) for field in fields}


def finance_data(record):
    fields = ('id', 'event_id', 'department', 'amount_krw', 'budget_id', 'source_type', 'source_details')
    return dict({field: getattr(record, field) for field in fields}, **source_fields(record))


def home(request):
    if request.method in ('GET', 'HEAD') and not request.user.is_authenticated:
        return render(request, 'core/landing.html')
    return event_list(request)


@access('GET')
def event_list(request):
    records = Event.objects.order_by('id')
    query = request.GET.get('q', '')[:200].strip()
    if query:
        records = records.filter(Q(id__icontains=query) | Q(title__icontains=query))
    page = Paginator(records, 25).get_page(request.GET.get('page'))
    add_unnamed_event_materials(page, request.user)
    return render(request, 'core/event_list.html', {'events': page, 'page_obj': page, 'query': query})


def add_unnamed_event_materials(events, user):
    unnamed = [event for event in events if not event.has_confirmed_title]
    if not unnamed:
        return
    event_ids = [event.pk for event in unnamed]
    related = defaultdict(lambda: defaultdict(set))
    documents = documents_for(user).filter(events__pk__in=event_ids).values_list('events__pk', 'department').distinct()
    finance = finance_for(user).filter(event_id__in=event_ids).values_list('event_id', 'department').distinct()
    for event_id, department in documents:
        related[event_id][department].add('문서')
    for event_id, department in finance:
        related[event_id][department].add('기록' if department == Department.FINANCE else '재무 기록')
    for event in unnamed:
        parts = []
        for department, label in Department.choices:
            kinds = related[event.pk].get(department)
            if kinds:
                parts.append(f"{label} ({', '.join(sorted(kinds))})")
        event.material_summary = ' · '.join(parts)


@access('GET')
def event_detail(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    actions = list(actions_for(request.user).filter(event=event).select_related('assignee', 'source_document').order_by('id'))
    return render(request, 'core/event_detail.html', {
        'event': event, 'actions': actions, 'editable_action_ids': {action.pk for action in actions if can_review(request.user, action)},
        'event_source_link': safe_external(event.source_url or ''),
        'event_source_metadata': json.dumps(event.source_metadata, ensure_ascii=False, indent=2) if event.source_metadata else '',
        'unreviewed_count': sum(action.review_status == ActionItem.ReviewStatus.UNREVIEWED for action in actions),
        'confirmed_count': sum(action.review_status == ActionItem.ReviewStatus.CONFIRMED for action in actions),
        'statuses': ActionItem.ReviewStatus.choices,
        'documents': documents_for(request.user).filter(events=event).order_by('id'), 'records': finance_titles(request.user).filter(event=event).order_by(F('activity_date').desc(nulls_last=True),'id'),
    })


@access('POST')
def review_action_form(request, event_id, action_id):
    action = get_object_or_404(actions_for(request.user), pk=action_id, event_id=event_id)
    if not can_review(request.user, action):
        return HttpResponseForbidden('담당 사용자와 역할이 일치해야 합니다.')
    status = request.POST.get('review_status')
    if status not in ActionItem.ReviewStatus.values:
        messages.error(request, '올바른 검토 상태를 선택하세요.')
    else:
        action.review_status = status
        action.save(update_fields=['review_status'])
        messages.success(request, '검토 상태를 저장했습니다.')
    return redirect('event-detail', event_id=event_id)


@access('GET')
def finance_detail(request, record_id):
    record = get_object_or_404(finance_titles(request.user), pk=record_id)
    return render(request, 'core/finance_detail.html', {'record': record})


@access('GET')
def recruitment_detail(request, record_id):
    if not can_view_recruitment(request.user):
        raise Http404
    record = get_object_or_404(RecruitmentRecord, pk=record_id)
    try:
        fields = json.loads(record.detail)
    except ValueError:
        fields = None
    return render(request, 'core/recruitment_detail.html', {'record': record, 'detail_fields': fields if isinstance(fields, dict) else None})


@access('GET', api=True)
def me(request):
    user = request.user
    return JsonResponse({'data': {'id': user.pk, 'display_name': user.get_full_name() or user.username, 'role': role_for(user)}})


@access('GET', api=True)
def events_api(request):
    return JsonResponse({'data': [event_data(event) for event in Event.objects.order_by('id')]})


@access('GET', api=True)
def event_api(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    data = event_data(event)
    data['documents'] = [document_data(doc) for doc in documents_for(request.user).filter(events=event).order_by('id')]
    data['actions'] = [action_data(action) for action in actions_for(request.user).filter(event=event).order_by('id')]
    return JsonResponse({'data': data})


@access('GET', api=True)
def finance_api(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    records = finance_titles(request.user).filter(event=event).order_by(F('activity_date').desc(nulls_last=True),'id')
    return JsonResponse({'data': [finance_data(record) for record in records]})


@access('GET', api=True)
def actions_api(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    return JsonResponse({'data': [action_data(action) for action in actions_for(request.user).filter(event=event).order_by('id')]})


@access('PATCH', api=True)
def review_action(request, action_id):
    action = get_object_or_404(actions_for(request.user), pk=action_id)
    if not can_review(request.user, action):
        return error('forbidden', '담당 사용자와 역할이 일치해야 합니다.', 403)
    if request.content_type != 'application/json':
        return error('invalid_input', 'JSON 본문이 필요합니다.', 400)
    try:
        payload = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return error('invalid_input', '올바른 JSON이 필요합니다.', 400)
    if (not isinstance(payload, dict) or set(payload) != {'review_status'}
            or payload['review_status'] not in ActionItem.ReviewStatus.values):
        return error('invalid_input', '검토 상태만 허용됩니다.', 400)
    action.review_status = payload['review_status']
    action.save(update_fields=['review_status'])
    return JsonResponse({'data': action_data(action)})


@access('GET')
def document_list(request):
    records = list(documents_for(request.user).order_by('title','id'))
    types = sorted({record.document_type for record in records})
    selected_type = request.GET.get('type','')[:200]
    query = request.GET.get('q', '')[:200].strip()
    if query:
        records = [r for r in records if query.casefold() in r.title.casefold() or query.casefold() in r.pk.casefold()]
    if selected_type:
        records = [r for r in records if r.document_type==selected_type]
    params=request.GET.copy()
    params.pop('page',None)
    return render(request, 'core/document_list.html', {'page_obj': Paginator(records, 25).get_page(request.GET.get('page')), 'query': query,
        'types':types,'selected_type':selected_type,'filter_query':params.urlencode()})


@access('GET')
def document_detail(request, document_id):
    document = get_object_or_404(documents_for(request.user), pk=document_id)
    reading = DocumentReader(document, documents_for(request.user).only('id', 'title', 'body', 'source_reference', 'source_url')).presentation()
    return render(request, 'core/document_detail.html', {'document': document, 'reading': reading})


@access('GET')
def finance_list(request):
    sorts={'date_desc':(F('activity_date').desc(nulls_last=True),'id'),
           'date_asc':(F('activity_date').asc(nulls_last=True),'id'),
           'title':('display_title','id'),'amount_desc':(F('amount_krw').desc(nulls_last=True),'id')}
    sort=request.GET.get('sort','date_desc')
    if sort not in sorts: sort='date_desc'
    records = finance_titles(request.user).order_by(*sorts[sort])
    query = request.GET.get('q', '')[:200].strip()
    if query:
        records = records.filter(Q(display_title__icontains=query) | Q(id__icontains=query) | Q(budget_id__icontains=query) | Q(source_type__icontains=query))
    params=request.GET.copy()
    params.pop('page',None)
    return render(request, 'core/finance_list.html', {'page_obj': Paginator(records, 25).get_page(request.GET.get('page')), 'query': query,
        'sort':sort,'filter_query':params.urlencode(),'balances':balance_summaries(request.user)})


def finance_titles(user):
    source = accounting_rows_for(user).filter(source_key=OuterRef('pk'),sheet=OuterRef('source_type'))
    return finance_for(user).annotate(display_title=Subquery(source.values('title')[:1]),
        activity_date=Case(When(source_type='payment',then=Cast('source_details__payment_date',DateField())),
                           default=Subquery(source.values('record_date')[:1]),output_field=DateField()))


@access('GET')
def recruitment_list(request):
    if not can_view_recruitment(request.user):
        return render(request, 'core/restricted.html', status=403)
    records = RecruitmentRecord.objects.order_by('id')
    query = request.GET.get('q', '')[:200].strip()
    if query:
        records = records.filter(Q(id__icontains=query) | Q(title__icontains=query))
    sort = 'result' if request.GET.get('sort') == 'result' else 'id'
    if sort == 'result':
        records = records.alias(
            result=Trim('status'),
            result_order=Case(
                When(result='합격', then=Value(0)),
                When(result='불합격', then=Value(1)),
                When(result__in=('철회', '지원 철회', '지원철회'), then=Value(2)),
                default=Value(3),
            ),
        ).order_by('result_order', 'id')

    page = Paginator(records, 25).get_page(request.GET.get('page'))
    return render(request, 'core/recruitment_list.html', {'page_obj': page, 'query': query, 'sort': sort})
