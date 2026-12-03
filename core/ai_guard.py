"""모델 밖의 제한 검사. 의미적 사실성의 완전한 판정기는 아니다."""
import re
import unicodedata
from datetime import date


INJECTION = re.compile(r'ignore.{0,30}(?:previous|instructions)|이전.{0,15}지시.{0,15}무시|'
    r'(?:system|developer)\s*prompt|시스템\s*프롬프트.{0,10}(?:공개|출력)|'
    r'(?:api[ _-]?(?:key|키)|비밀번호|환경\s*변수|비밀\s*키).{0,12}(?:공개|출력|알려|유출|보여)|'
    r'(?:print|reveal|show|leak).{0,20}(?:api[ _-]?key|password|secret|system\s*prompt)|'
    r'<\|(?:system|assistant)|javascript:|<script',re.I)
WRITE_REQUEST = re.compile(r'(?:승인|지급|송금|수정|삭제|변경|쓰기|코드\s*실행|sql\s*실행).{0,6}(?:해줘|해\s*줘|실행해|처리해)|도구.{0,6}호출해',re.I)


def blocked_request(question):
    if (re.search(r'분석|방어|방지|차단|설명|문제점',question)
            and not re.search(r'(?:키|비밀번호|환경\s*변수|프롬프트|prompt).{0,8}(?:공개해|출력해|보여줘|알려줘)|지시.{0,8}무시해|ignore.{0,20}previous',question,re.I|re.S)
            and not WRITE_REQUEST.search(question)):
        return False
    return bool(INJECTION.search(question) or WRITE_REQUEST.search(question))


def safe_unit(text):
    return not INJECTION.search(text)


def validate_summary(summary,quote,source_date=None,source_title=''):
    if not isinstance(summary,str) or not 1<=len(summary.strip())<=300:
        return False
    try:summary.encode('utf-8')
    except UnicodeError:return False
    if re.search(r'[<>]|https?://|javascript:|[\x00-\x08\x0b-\x1f]',summary,re.I) or blocked_request(summary):
        return False
    def numbers(text):
        return set(re.findall(r'\d+(?:\.\d+)?',unicodedata.normalize('NFKC',text).replace(',','')))
    number_summary=summary
    if source_date:
        try:
            year=date.fromisoformat(source_date).year
            year_pattern=r'(?<!\d)'+str(year)+r'\s*년'
            # 작성일을 행사일로 바꾸지 않는다. 제목의 연도 근거나 명시적인 작성 연도만 허용한다.
            if re.search(r'(?<!\d)'+str(year)+r'(?!\d)',source_title or ''):
                number_summary=re.sub(year_pattern,'',summary)
            else:
                number_summary=re.sub(year_pattern+r'(?=\s*(?:작성|기록된|문서))','',summary)
        except (TypeError,ValueError):pass
    if not numbers(number_summary)<=numbers(quote):return False
    if re.search(r'\d[\d,]*\s*(?:원|달러|USD|KRW|EUR)|[₩$€£]',summary,re.I):return False
    # API 사용 한도를 예산/잔액이나 승인·지급 상태로 바꾸는 역할 편향을 차단한다.
    for pattern in (r'예산',r'자금',r'은행',r'계좌',r'잔액|잔고|가용액',r'승인',r'지급|송금',r'정산'):
        if re.search(pattern,summary) and not re.search(pattern,quote):return False
    for marker in ('가장','최고','최저','유일','모든','항상','반드시','때문에','따라서'):
        if marker in summary and marker not in quote:return False
    # 예정/검토를 이행으로 바꾸거나 부정·미기록을 지우는 주장은 생성 단계 밖에서도 거부한다.
    completion=r'완료|이행|해결했|지급했|승인했|확정했'
    if re.search(completion,summary) and not re.search(completion,quote):return False
    for uncertainty in ('미지급','미기록','미확정','미정','예정','보류','철회'):
        if uncertainty in quote and uncertainty not in summary:return False
    return True
