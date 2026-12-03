"""로컬 개념 확장 + IDF 문자 유사도. 학습 임베딩/외부 색인이 아니다."""
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .document_reading import split_export


CONCEPTS = {
    'loop': ('무한 실행','끝없이 반복','계속 돌아','반복 호출','검색을 반복','중단 조건','재시도','loop'),
    'quota': ('할당량','이용량','한도','소진','바닥났','다 썼','사용량','quota'),
    'workshop': ('워크숍','워크샵','워크샾','workshop'),
    'hackathon': ('해커톤','해커턴','hackathon'),
    'security': ('권한','보안','최소 권한','인증정보','접근 제어','security'),
    'retrospective': ('회고','되돌아','원인','뭐가 잘못','실패 이유','재발 방지'),
    'actions': ('후속','다음 조치','다음 행동','다음에 할','하기로','누가','담당','고치기로'),
    'draft': ('미정','미확정','정해지지','확정되지','초안','아직 정하지'),
    'recruitment': ('채용','지원서','모집','면접','입사'),
    'collaboration': ('산학협력','외부기관','협력 프로그램'),
    'finance': ('재무','회계','정산','지급','지출','금액','비용','돈','얼마'),
    'balance': ('잔액','가용','남은 돈','남은 금액','은행 잔고'),
}
STOP = {'관련','자료','문서','내용','질문','요약','요약해줘','알려줘','정리해줘','설명해줘','간단히','함께',
        '무엇','어떻게','어떤','대한','있는','없어','해줘','계산해줘','확인해줘','주요','실제','지금','현재'}


def normalize(value):
    value=unicodedata.normalize('NFKC',value).lower()
    return value.replace('워크샾','워크숍').replace('워크샵','워크숍').replace('해커턴','해커톤')


def concepts(value):
    value=re.sub(r'\s+','',normalize(value))
    return {key for key,aliases in CONCEPTS.items() if any(re.sub(r'\s+','',a) in value for a in aliases)}


def event_topics(value):
    scope=concepts(value) & {'hackathon','workshop','recruitment','collaboration'}
    # 행사 참가자 모집은 직원 채용이라는 새 주제를 뜻하지 않는다.
    if len(scope)>1 and 'recruitment' in scope and not re.search(r'채용|면접|입사|직원|인재',value):
        scope.remove('recruitment')
    return scope


def words(value):
    tokens=re.findall(r'[가-힣a-z0-9_-]{2,}',normalize(value))
    return {stem for token in tokens if (stem:=re.sub(r'(에서는|에서|으로|에게|했던|했던데|했던지|했던가|은|는|을|를|의|과|와|이|가)$','',token)) not in STOP and len(stem)>1}


def grams(value):
    value=re.sub(r'[^가-힣a-z0-9]','',normalize(value))
    return {value[i:i+n] for n in (2,3) for i in range(len(value)-n+1)}


@lru_cache(maxsize=256)
def features(title,body):
    # 코드/속성의 흔한 표현보다 사람이 읽는 제목과 본문 구역을 먼저 평가한다.
    body=re.sub(r'```.*?```','',body,flags=re.S)[:40000]
    headings=' '.join(re.findall(r'^#+\s*(.+)$',body,re.M))
    return words(title),grams(title),concepts(title),words(body),grams(body),concepts(body),headings


def rank(user,question,docs,identifiers,limit):
    from .permissions import role_for
    qwords=words(question);qgrams=grams(' '.join(qwords));qconcepts=concepts(question)
    parsed=[];freq=Counter()
    events={key for key in identifiers if key.startswith('EVT-')}
    for doc in docs:
        _,body=split_export(doc)
        f=features(doc.title,body)
        freq.update(qgrams & (f[1]|f[4]))
        parsed.append((doc,body,f))
    scores=[]
    for doc,body,f in parsed:
        title_words,title_grams,title_concepts,body_words,body_grams,body_concepts,headings=f
        linked={event.pk for event in doc.events.all()}
        direct=str(doc.pk).upper() in identifiers or bool(events & linked)
        mentioned=any(re.search(r'(?<![A-Za-z0-9_-])'+re.escape(key)+r'(?![A-Za-z0-9_-])',
                                str(doc.pk)+'\n'+body,re.I) for key in identifiers)
        if identifiers and not (direct or mentioned): continue
        title_hits=qwords & title_words;body_hits=qwords & body_words
        common=qgrams & (title_grams|body_grams)
        weighted=sum(math.log(1+len(docs)/(1+freq[g])) for g in common)
        total=sum(math.log(1+len(docs)/(1+freq[g])) for g in qgrams) or 1
        similarity=weighted/total
        semantic=qconcepts & (title_concepts|body_concepts)
        # 추측성 약한 문자 일치만 있으면 결과를 꾸며 내지 않는다.
        if not (direct or mentioned or title_hits or (body_hits and similarity>.3)
                or len(semantic)>=2 or (similarity>.65 and len(common)>=4)):
            continue
        score=(120 if direct else 0)+(50 if mentioned else 0)+15*len(title_hits)+3*len(body_hits)
        score+=30*len(qconcepts & title_concepts)+5*len(semantic)+12*similarity
        if 'retrospective' in qconcepts and '회고' in doc.title:score+=35
        if 'actions' in qconcepts and re.search(r'후속|다음 조치|다음 행동',headings):score+=10
        scores.append((score,doc))
    scores.sort(key=lambda pair:(-pair[0],pair[1].department!=role_for(user),str(pair[1].pk)))
    return [doc for _,doc in scores[:limit]]


def rank_queries(user,question,docs,identifiers,limit,queries=()):
    """의미 확장어를 한 긴 문장으로 합쳐 희석하지 않고 각 검색 순위를 합친다."""
    if not queries or identifiers:return rank(user,question,docs,identifiers,limit)
    scores={};records={}
    for query in dict.fromkeys([question,*queries[:6]]):
        for position,doc in enumerate(rank(user,query,docs,set(),limit),1):
            scores[doc.pk]=scores.get(doc.pk,0)+1/(60+position)
            records[doc.pk]=doc
    return [records[key] for key in sorted(scores,key=lambda k:(-scores[k],str(k)))[:limit]]
