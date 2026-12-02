"""읽기 전용 원본 시트 탐색. 모든 선택지와 연결도 조회자 범위에서 구한다."""
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .models import AccountingRow, Department
from .permissions import accounting_rows_for, role_for
from .views import access


SORTS = {'date_desc': ('-record_date', 'source_key'), 'date_asc': ('record_date', 'source_key'),
         'title': ('title', 'source_key'), 'amount_desc': ('-amount_krw', 'source_key')}
MONEY_COLUMNS = {'편성액','집행액','승인된 미지급액','잔여 예산','미지급 반영 잔여 예산',
                 '기초 잔액','예상 수입','실제 수입','실제 지출','잔액','지급 반영 잔액',
                 '검토 전 요청액','금액','요청액','승인액','예정액'}


def permitted_sheet(request, sheet):
    if sheet not in AccountingRow.Sheet.values:
        raise Http404
    if sheet == 'policy' and role_for(request.user) not in ('ceo','finance'):
        return None
    return accounting_rows_for(request.user).filter(sheet=sheet)


@access('GET')
def sheet_list(request, sheet):
    rows = permitted_sheet(request, sheet)
    if rows is None:
        return render(request, 'core/restricted.html', {'restriction_message':'이 자료는 CEO·재무 역할에만 허용됩니다.'}, status=403)
    section = request.GET.get('section', 'detail')
    if section not in ('detail','summary') or (section == 'summary' and sheet != 'budget'):
        raise Http404
    if section == 'summary' and role_for(request.user) not in ('ceo','finance'):
        return render(request, 'core/restricted.html', {'restriction_message':'이 자료는 CEO·재무 역할에만 허용됩니다.'}, status=403)
    rows = rows.filter(section=section)
    # 선택지에도 다른 부서의 항목명/상태가 들어가지 않는다.
    options = {name:list(rows.exclude(**{name:None}).exclude(**{name:''}).order_by(name).values_list(name,flat=True).distinct())
               for name in ('category','status','department')}
    selected = {name:request.GET.get(name,'')[:200] for name in options}
    for name,value in selected.items():
        if value:
            rows = rows.filter(**{name:value})
    query = request.GET.get('q','')[:200].strip()
    if query:
        rows = rows.filter(Q(title__icontains=query)|Q(source_key__icontains=query)|Q(category__icontains=query))
    sort = request.GET.get('sort','date_desc')
    if sort not in SORTS:
        sort = 'date_desc'
    ordering = SORTS[sort]
    if section == 'summary':
        ordering = {'date_desc':('-as_of','source_key'),'date_asc':('as_of','source_key'),
                    'title':('title','source_key'),'amount_desc':('-data__실제 지출','source_key')}[sort]
    department_options = [(value,Department(value).label) for value in options['department']]
    params = request.GET.copy()
    params.pop('page',None)
    return render(request,'core/accounting_list.html',{
        'sheet':sheet,'sheet_label':AccountingRow.Sheet(sheet).label,'section':section,
        'options':options,'selected':selected,'query':query,'sort':sort,
        'department_options':department_options,
        'amount_label':'실제 지출' if section=='summary' else {'budget':'편성액','transaction':'거래 금액','claim':'요청액','payment':'예정액','policy':'금액 (해당 없음)'}[sheet],
        'filter_query':params.urlencode(),
        'page_obj':Paginator(rows.order_by(*ordering),25).get_page(request.GET.get('page'))})


@access('GET')
def sheet_detail(request, sheet, source_key):
    rows = permitted_sheet(request,sheet)
    if rows is None:
        raise Http404
    row = get_object_or_404(rows, source_key=source_key)
    allowed = accounting_rows_for(request.user)
    links = []
    candidates = [('budget',row.data.get('예산 ID')),('transaction',row.data.get('연결 거래 ID'))]
    origin = {'정산':'claim','직접 지급':'payment'}.get(row.data.get('원천 유형'))
    if origin:
        candidates.append((origin,row.data.get('원천 ID')))
    for kind,key in candidates:
        if key and not (kind==row.sheet and key==row.source_key):
            linked = allowed.filter(sheet=kind,source_key=key).first()
            if linked:
                links.append(linked)
    # 예산에서 요청/거래로 이동할 때도 동일한 범위만 허용한다.
    if sheet == 'budget' and row.section == 'detail':
        links.extend(allowed.exclude(sheet='budget').filter(**{'data__예산 ID':row.source_key}).order_by('sheet','source_key'))
    fields = [{'label':label,'value':value,'money':label in MONEY_COLUMNS} for label,value in row.data.items()]
    return render(request,'core/accounting_detail.html',{'row':row,'fields':fields,'links':links})
