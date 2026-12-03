"""과거 근거를 활용하는 읽기 전용 준비 브리핑. 외부 전송/새 관계/쓰기 없음."""
import hashlib
import re

from django.urls import reverse
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .ai_search import concepts, normalize, words
from .permissions import documents_for, finance_for


def preparation_intent(question):
    q = normalize(question)
    return bool(re.search(r'고려|챙겨|챙길|체크리스트|유의|주의할|준비.*(?:위해|사항|어떻게|할까|뭐|무엇)|'
                          r'(?:계획|준비).*(?:세워|세울|도와|조언)|어떻게.*준비|준비(?:할|하려)|'
                          r'놓치지|진행.*좋을', q))


def question_period(question):
    today = timezone.localdate()
    if re.search(r'내후년|다다음\s*해', question):
        year = today.year + 2
    elif re.search(r'내년|다음\s*해|차년도', question):
        year = today.year + 1
    else:
        years = re.findall(r'(20\d{2})\s*년', question)
        year = int(years[-1]) if years else None
    return today, year


def reference_events(question, matcher, *, search_question=None):
    # 준비 대상의 미래 연도/반기는 과거 참고 자료를 배제하는 검색 조건이 아니다.
    query = re.sub(r'20\d{2}\s*년?|상반기|하반기', '', search_question or question)
    events=matcher(query,topic_question=question)
    # 기본 준비 참고는 이미 열린 행사다. 명시 ID는 사용자가 고른 범위를 유지한다.
    if re.search(r'EVT-[A-Za-z0-9-]+',question,re.I):
        return events
    today=timezone.localdate()
    return [e for e in events if (e.event_date<=today if e.event_date else
            not any(int(y)>today.year for y in re.findall(r'20\d{2}',e.title)))]


def catalog(user, events, selected=None, context_ids=()):
    docs = documents_for(user).prefetch_related('events')
    if selected:
        return list(docs.filter(pk=selected)), []
    if context_ids:
        return list(docs.filter(pk__in=context_ids).order_by('pk')[:12]), []
    ids = [e.pk for e in events]
    docs = list(docs.filter(events__pk__in=ids).distinct().order_by('-document_date', 'pk')[:12])
    # 정산·거래를 합산하지 않고 기존 정규 기록의 열람 링크만 제공한다.
    records = list(finance_for(user).filter(event_id__in=ids).order_by('-as_of', 'pk')[:6])
    return docs, records


@sensitive_variables()
def briefing(user, question, events, selected=None, context_ids=(), *, search_question=None, deadline=None,queries=()):
    from .ai_agent import empty_answer, source, summarize, retrieve, MAX_DOCUMENTS
    from .ai_semantic import approved_documents
    from .ai_search import rank_queries
    today, year = question_period(question)
    query = search_question or question
    docs, records = catalog(user, events, selected, context_ids)
    if not docs and not selected and not context_ids:
        query = re.sub(r'20\d{2}\s*년?|상반기|하반기', '', query)
        candidates = retrieve(user, query,queries=queries)[0]
        scope = concepts(query) & {'hackathon','workshop','recruitment','collaboration'}
        generic = {'내년','내후년','다음','준비','고려','사항','위해','계획','필요','뭐야','할까','챙겨야'}
        terms = {w for w in words(query) if len(w)>=2 and not any(g in w for g in generic)}
        docs = [d for d in candidates if (scope & concepts(d.title)) or
                (len(d.title)>=6 and d.title in query) or any(w in normalize(d.title) for w in terms)]
    approved = approved_documents(docs)
    chosen = approved[:MAX_DOCUMENTS] if selected or context_ids else rank_queries(user,query,approved,set(),MAX_DOCUMENTS,queries)
    result = empty_answer(user, '자료를 찾지 못했습니다. 주제나 자료 제목을 알려주시면 범위를 좁힐 수 있습니다.')
    if docs:
        result.update(status='unavailable' if any(d.body for d in docs) else 'no_evidence',
            answer='참고 자료를 찾았습니다. 현재 전송 승인 범위 또는 AI 사용 설정에서는 구체적인 요약을 생성할 수 없습니다. 자료 상세에서 원문을 확인해 주세요.')
    if chosen:
        result = summarize(user,question,chosen,[],[],deadline=deadline,purpose='preparation')
    result['retrieval'] = 'question_semantics_local_search_confirmed_links'
    result['answer_mode'] = 'evidence_preparation'
    result.setdefault('verification','not_generated')
    items=[]
    for section in ('main','questions','actions'):
        for item in result['sections'][section]:
            if 'summary' not in item:continue
            items.append(dict(key=str(item['claim_id']), title=item['summary'],fact=item['summary'],
                proposal='이 기록에서 확인된 내용을 이번 계획에도 적용할 수 있는지, 달라진 조건은 없는지 검토해 보세요.',
                evidence_id=f'P{len(items)+1}',source_id=item['source_id'],quote=item['quote'],line=item['line']))
    included={s['id'] for s in result['sources']}
    for doc in docs:
        if f'document:{doc.pk}' in included:continue
        result['sources'].append(source(doc,'document','',text_scope='catalog_only',
            href=reverse('document-detail',args=[doc.pk]),document_date=doc.document_date,
            event_ids=[e.pk for e in doc.events.all()],body_available=bool(doc.body),
            original_sha256=hashlib.sha256((doc.body or '').encode()).hexdigest()))
    for event in events[:6]:
        result['sources'].append(source(event,'event','',event_date=event.event_date,
            text_scope='catalog_only',href=reverse('event-detail',args=[event.pk])))
    from .models import AccountingRow
    for record in records:
        row=AccountingRow.objects.filter(sheet=record.source_type,source_key=record.pk).first()
        entry=source(record,'finance','',text_scope='catalog_only',
            href=reverse('finance-detail',args=[record.pk]),event_id=record.event_id)
        entry['title']=row.title if row and row.title else record.kind_label
        result['sources'].append(entry)
    half='상반기' if '상반기' in question else '하반기' if '하반기' in question else None
    target=(f'{year}년' if year else '이번 업무')+(' '+half if half else '')
    unknowns=f'{target}의 일정·담당자·기한·예산·승인 상태는 참고 자료만으로 모두 확정할 수 없습니다.'
    result['preparation']=dict(question_date=today,target_year=year,target_half=half,considerations=items,
        unknowns=unknowns,basis='verified_source_summaries' if items else 'reference_catalog_only')
    if items:
        from .ai_personalization import finance_frame, question_focus
        from .permissions import role_for
        if role_for(user)=='finance' and records and not question_focus(question):
            result['personalization']=finance_frame('finance',[f'finance:{r.pk}' for r in records])
        result['answer']=f'{target} 준비에 참고할 내용을 자료에서 확인했습니다.\n\n자료에서 확인한 내용\n'+ '\n'.join(
            f'• {i["fact"]} [{i["evidence_id"]}]' for i in items)
        result['answer']+='\n\n준비하며 검토할 제안\n위 기록의 결과와 이번 조건을 대조해 적용할 항목을 검토해 보세요. 새 담당자·기한·예산을 정한 것은 아닙니다.\n\n아직 확인할 항목\n'+unknowns
        result['answer']=result['personalization']['note']+'\n\n'+result['answer']
    elif result['status']=='answered':
        result.update(status='no_evidence',answer='확보된 자료에서 검증된 요약 근거가 충분하지 않습니다. 아래 자료를 확인해 주세요.')
    if len(approved)<sum(bool(d.body) for d in docs):
        result['warnings'].append('전송 승인이 확인되지 않은 원문은 AI에 보내지 않고 자료 목록으로 제공합니다.')
    if records:
        result['answer']+='\n\n연결된 재무 기록은 출처 목록에서 기준일과 함께 열람할 수 있습니다. 새 예산으로 합산하지 않았습니다.'
    return result
