"""승인 역할은 근거의 관심 순서다. 권한·사실·원문·금액을 바꾸지 않는다."""
import re
from django.views.decorators.debug import sensitive_variables


FOCUS = {
    'operations': ('운영', '진행·자료 접수·환경 점검·장애 대응·인수인계',
                   r'진행표|발표\s*자료|제출|접수|장비|환경\s*점검|장애|대체\s*진행|인수인계|동선|체크리스트'),
    'education': ('교육', '교육 내용·실습 환경·학습 이해·질문과 피드백',
                  r'교육|실습|학습|수강|커리큘럼|피드백|이해|학습자|최소\s*권한|도구\s*보안'),
    'finance': ('재무', '원본 금액·지급 상태·기준일·예산과 정산 근거',
                r'비용|예산|정산|지급|거래|금액|잔액|지출|재무|회계'),
    'ceo': ('CEO', '목표·의사결정·부서 간 의존성과 위험',
            r'목표|성과|의사결정|부서\s*간|전사|위험|결정|보류|효과'),
}
PRIMARY = {
    'operations':r'진행표|발표\s*자료|접수|환경\s*점검|인수인계|장애\s*대응',
    'education':r'실습|학습자|커리큘럼|피드백|교육\s*내용',
    'finance':r'정산|지급|예산|거래|금액|잔액',
    'ceo':r'의사결정|부서\s*간|전사|목표|성과',
}


@sensitive_variables()
def question_focus(question):
    # 서버 순서의 보조 신호다. 모델은 동의어·부정까지 포함한 실제 질문을 먼저 따라야 한다.
    question=re.sub(r'[^,.;?]*(?:말고|제외하고|빼고)','',question)
    return [role for role,(label,_,pattern) in FOCUS.items()
            if re.search(pattern,question) or re.search(re.escape(label)+r'\s*(?:관점|중심|업무)',question,re.I)]


@sensitive_variables()
def priority(question, role, text):
    explicit=question_focus(question)
    question_score=sum(bool(re.search(FOCUS[r][2],text)) for r in explicit)
    role_score=(int(bool(re.search(FOCUS[role][2],text)))+
                2*int(bool(re.search(PRIMARY[role],text)))) if role in FOCUS else 0
    return question_score,role_score


def model_context(role, question):
    label,focus,_=FOCUS[role]
    return dict(role=role,label=label,focus=focus,question_first=True,
                explicit_focus=question_focus(question),equal_read_access=True,
                missing_evidence='Use common evidence when role-relevant evidence is absent; do not invent it.')


@sensitive_variables()
def ordered_units(units, question, role):
    result=[]
    for unit in units:
        question_score,role_score=priority(question,role,unit['section']+' '+unit['text'])
        result.append(dict(unit,question_relevance=question_score,role_relevance=role_score))
    return sorted(result,key=lambda u:(-u['question_relevance'],-u['role_relevance'],u['line']))


@sensitive_variables()
def preferred_evidence(units, question):
    explicit=bool(question_focus(question))
    candidates=[]
    for source_id,group in units.items():
        for unit in group:
            score=unit['question_relevance'] if explicit else unit['role_relevance']
            if score and unit['category']=='main' and unit['section']:
                candidates.append((score,source_id,unit['line']))
    return [dict(source_id=source,line=line) for _,source,line in
            sorted(candidates,key=lambda v:(-v[0],v[1],v[2]))[:3]]


@sensitive_variables()
def order_verified(result, units, question, role):
    """검증을 마친 인용만 정렬한다. claim_id/quote/line과 사실 집합은 그대로 둔다."""
    matches=[]
    for items in result['sections'].values():
        def score(item):
            original=next(u for u in units[item['source_id']] if u['line']==item['line'])
            return priority(question,role,original['section']+' '+original['text'])
        items.sort(key=lambda i:tuple(-s for s in score(i)))
        matches.extend((item,score(item)) for item in items)
    if not matches:return
    label,focus,_=FOCUS[role]
    explicit=question_focus(question)
    question_hits=[i for i,s in matches if s[0]]
    role_hits=[i for i,s in matches if s[1]]
    if explicit and question_hits:
        mode='question_first';chosen=question_hits
        note=f'{label} 관점으로 읽되 질문하신 내용을 먼저 정리했습니다.'
    elif explicit:
        mode='common_evidence';chosen=[]
        note='이번 검증 요약에는 질문하신 관심사를 직접 뒷받침하는 근거가 선택되지 않았습니다. 관련 원문을 함께 확인해 주세요.'
    elif role_hits:
        mode='role_context';chosen=role_hits
        note=f'{label} 관점에서 {focus}에 관련된 근거를 먼저 정리했습니다.'
    else:
        mode='common_evidence';chosen=[]
        note=f'이번 검증 요약에는 {label}에 특화된 근거가 없어 질문에 답할 공통 내용을 정리했습니다.'
    result['personalization']=dict(role=role,label=label,focus=focus,mode=mode,note=note,
        source_ids=list(dict.fromkeys(i['source_id'] for i in chosen)),
        claim_ids=[i['claim_id'] for i in chosen if 'claim_id' in i])


def finance_frame(role, source_ids):
    label,focus,_=FOCUS[role]
    notes={
        'ceo':'원본 금액·지급 상태·기준일을 구분해 의사결정 자료로 검토하세요.',
        'education':'업무 준비에 참고할 재무 기록의 원본 상태와 기준일을 확인하세요.',
        'operations':'업무 진행과 마감을 검토할 때 연결된 정산·지급의 상태와 기준일을 확인하세요.',
        'finance':'원본 금액과 승인·미지급·지급 상태 및 기준일을 대조하세요.',
    }
    return dict(role=role,label=label,focus=focus,mode='source_context',
        note=f'{label} 관점: '+notes[role],source_ids=source_ids,claim_ids=[])
