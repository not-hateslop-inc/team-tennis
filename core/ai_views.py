import json
import os
import time

from django.core.cache import cache
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables

from .ai_agent import ask
from .views import access, error
from .permissions import documents_for
from . import ai_context


@access('GET')
def question_page(request):
    response=render(request,'core/ai_question.html',{
        'documents':documents_for(request.user).order_by('title','id'),
        'external_enabled':os.environ.get('AI_EXTERNAL_DATA_APPROVED')=='1',
    })
    response['Cache-Control']='no-store'
    return response


@sensitive_post_parameters()
@sensitive_variables()
@access('POST', api=True)
def ask_api(request):
    if request.content_type != 'application/json':
        return error('invalid_input', 'JSON 본문이 필요합니다.', 400)
    if len(request.body) > 8192:
        return error('invalid_input', '요청이 너무 큽니다.', 400)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeError):
        return error('invalid_input', 'JSON 형식을 확인하세요.', 400)
    if not isinstance(data, dict) or set(data) - {'question', 'document_id', 'context'}:
        return error('invalid_input', 'question, 선택 document_id/context만 허용합니다.', 400)
    question, document_id = data.get('question'), data.get('document_id')
    if (not isinstance(question, str) or not question.strip() or len(question) > 1000
            or any(ord(c)<32 and c not in '\n\t\r' for c in question)):
        return error('invalid_input', '질문은 1~1000자 문자열이어야 합니다.', 400)
    if document_id is not None and (not isinstance(document_id, str) or not document_id or len(document_id) > 100):
        return error('invalid_input', '문서 ID 형식을 확인하세요.', 400)
    try:
        question.encode('utf-8')
        if document_id is not None:document_id.encode('utf-8')
    except UnicodeError:
        return error('invalid_input','올바른 유니코드 문자열이 필요합니다.',400)
    refs=[]
    if data.get('context') is not None:
        try:refs=ai_context.resolve(request.user,data['context'],question)
        except (signing.BadSignature,KeyError,TypeError,ValueError):
            return error('invalid_context','이전 문맥이 만료되거나 변경됐습니다. 자료를 지정해 새로 질문해 주세요.',400)
    # shortcut: 로컬 시연용 프로세스 캐시 제한. 다중 worker 배포 전에 공유 캐시로 변경한다.
    bucket = int(time.time() // 60)
    key = f'ai-requests:{request.user.pk}:{bucket}'
    cache.add(key, 0, timeout=120)
    if cache.incr(key) > 5:
        return error('rate_limited', '분당 질문 한도(5회)입니다.', 429)
    if refs and not document_id:
        result=ask(request.user,question.strip(),context_refs=refs)
    else:
        result=ask(request.user, question.strip(), document_id)
    result['context']=ai_context.issue(request.user,result['sources'])
    response = JsonResponse({'data': result})
    response['Cache-Control'] = 'no-store'
    return response
