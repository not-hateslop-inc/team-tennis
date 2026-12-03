"""과거 근거를 활용하는 읽기 전용 준비 브리핑. 외부 전송/새 관계/쓰기 없음."""
import hashlib
import re

from django.urls import reverse
from django.utils import timezone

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


def reference_events(question, matcher):
    # 준비 대상의 미래 연도/반기는 과거 참고 자료를 배제하는 검색 조건이 아니다.
    query = re.sub(r'20\d{2}\s*년?|상반기|하반기', '', question)
    events=matcher(query)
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


# 요약은 주제의 존재만 설명한다. 과거 사건의 발생/부정/완료/인과를 추론하지 않는다.
# 제안은 원문에 이미 약속된 조치가 아니며 담당자·기한·새 수치를 붙이지 않는다.
TOPICS = (
    ('presentation', r'(?=.*(?:환경|실행|점검))(?=.*(?:별도|분리)).*(?:발표|제출)', r'.', '발표 자료와 실행 점검',
     '발표 자료 확인과 실행·환경 점검의 구분을 다루는 기록입니다.', '자료 제출 확인과 실행 점검을 나눈 준비 목록을 검토해 보세요.'),
    ('resources', r'키|사용량', r'분리|알림|점검|한도', '자원과 사용량',
     '자원·키 또는 사용량 관리 기준을 다루는 기록입니다.', '이번 행사에 적용할 자원 분리와 사용량 점검 기준을 검토해 보세요.'),
    ('stop', r'중단|재시도|실행\s*횟수', r'조건|제한|상한|점검|최대', '실행 중단 기준',
     '실행 중단이나 재시도 제한을 다루는 기록입니다.', '실습을 멈출 조건과 재시도 제한을 사전 점검할지 검토해 보세요.'),
    ('fallback', r'장비|연결|장애', r'대체|데모', '장애와 대체 진행',
     '장비·연결 문제와 대체 진행을 다루는 기록입니다.', '장애가 생겼을 때 사용할 대체 진행안을 검토해 보세요.'),
    ('security', r'권한|보안|인증', r'최소|도구|접근|점검', '접근과 도구 보안',
     '접근 권한 또는 도구 보안을 다루는 기록입니다.', '참여자가 사용할 권한과 도구의 보안 점검 항목을 검토해 보세요.'),
    ('records', r'기록|회고', r'근거|이유|변경|재사용|결정', '결정과 변경의 기록',
     '결정 근거나 변경 이유를 남기는 기록을 다룹니다.', '행사 중 결정과 변경 이유를 다음 회고에 연결할 기록 방식을 검토해 보세요.'),
)


def briefing(user, question, events, selected=None, context_ids=()):
    from .ai_agent import empty_answer, source, units_for
    today, year = question_period(question)
    docs, records = catalog(user, events, selected, context_ids)
    if not docs and not selected and not context_ids:
        # 행사 연결이 없어도 제목/본문 검색 자료는 참고할 수 있다. 행사 관계로 주장하지 않는다.
        from .ai_agent import retrieve
        query = re.sub(r'20\d{2}\s*년?|상반기|하반기', '', question)
        candidates = retrieve(user, query)[0]
        scope = concepts(query) & {'hackathon','workshop','recruitment','collaboration'}
        generic = {'내년','내후년','다음','준비','고려','사항','위해','계획','필요','뭐야','할까','챙겨야'}
        terms = {w for w in words(query) if len(w)>=3 and not any(g in w for g in generic)}
        docs = [d for d in candidates if (scope & concepts(d.title)) or
                (len(d.title)>=6 and d.title in query) or any(w in normalize(d.title) for w in terms)]
    result = empty_answer(user, '')
    result.update(answer_mode='evidence_preparation', verification='server_topic_rules_exact_quotes',
                  retrieval='confirmed_events_and_local_reference_search', model=None, usage=None)
    items = []
    used = set()
    excerpts = {}
    for doc in docs:
        for unit in units_for(doc):
            # 기존 원문 검사를 유지하고 지나치게 긴 행은 인용 대상으로 사용하지 않는다.
            if len(unit['text']) > 1200:
                continue
            for key, first, second, title, fact, proposal in TOPICS:
                if key in used or not (re.search(first, unit['text']) and re.search(second, unit['text'])):
                    continue
                used.add(key)
                item = dict(key=key, title=title, fact=fact, proposal=proposal,
                            source_id=f'document:{doc.pk}', quote=unit['text'], line=unit['line'],
                            evidence_id=f'P{len(items)+1}')
                items.append(item)
                excerpts.setdefault(doc.pk, []).append(unit['text'])
    for doc in docs:
        text = '\n'.join(dict.fromkeys(excerpts.get(doc.pk, [])))
        result['sources'].append(source(doc, 'document', text,
            href=reverse('document-detail', args=[doc.pk]), document_date=doc.document_date,
            event_ids=[e.pk for e in doc.events.all()], body_available=bool(doc.body),
            text_scope='selected_evidence' if text else 'catalog_only',
            original_sha256=hashlib.sha256((doc.body or '').encode()).hexdigest()))
    for event in events[:6]:
        result['sources'].append(source(event, 'event', '', event_date=event.event_date,
            text_scope='catalog_only', href=reverse('event-detail', args=[event.pk])))
    for record in records:
        from .models import AccountingRow
        row=AccountingRow.objects.filter(sheet=record.source_type,source_key=record.pk).first()
        entry=source(record, 'finance', '', text_scope='catalog_only',
            href=reverse('finance-detail', args=[record.pk]), event_id=record.event_id)
        entry['title']=row.title if row and row.title else record.kind_label
        result['sources'].append(entry)
    target = f'{year}년' if year else '다음 행사'
    unknowns = f'{target}의 일정·담당자·기한·예산·승인 상태는 아래 참고 자료만으로 모두 확정할 수 없습니다.'
    result['preparation'] = dict(question_date=today, target_year=year, considerations=items,
                               unknowns=unknowns, basis='reference_materials')
    if items:
        result.update(status='answered', answer=f'{target} 준비는 아래 {len(items)}가지 항목부터 검토해 보세요. 아래 참고 자료를 근거로 정리했습니다.\n\n'
            '자료에서 확인한 내용\n' + '\n'.join(f'• {i["fact"]} [{i["evidence_id"]}]' for i in items)
            + '\n\n준비하며 검토할 제안\n' + '\n'.join(f'• {i["proposal"]} [{i["evidence_id"]}]' for i in items)
            + '\n\n아직 확인할 항목\n' + unknowns)
    elif result['sources']:
        result['answer'] = '참고할 수 있는 자료를 찾았습니다. 확보된 본문에서 구체적인 준비 항목을 뒷받침할 근거는 충분하지 않습니다.\n' + unknowns
    else:
        result['answer'] = '확보된 자료에서 준비에 참고할 근거를 찾지 못했습니다. 주제나 자료 제목을 알려주시면 범위를 좁힐 수 있습니다.'
    if records:
        result['answer'] += '\n\n연결된 과거 재무 기록도 출처 목록에서 열람할 수 있습니다. 새 행사 예산으로 합산하지 않았습니다.'
    return result
