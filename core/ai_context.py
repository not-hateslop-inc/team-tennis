"""질문/답변 본문을 저장하지 않는 10분짜리 서명된 자료 참조."""
import hashlib
import json
import re

from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder

from .models import Document,Event,FinanceRecord,AccountingRow
from .permissions import role_for

MODELS={'document':Document,'event':Event,'finance':FinanceRecord,'accounting':AccountingRow}
SALT='ai-source-context/v1'
FOLLOWUP=re.compile(r'^(그럼|그\s*(내용|자료|행사|정산)|방금|이어서|앞서)')


def fingerprint(record):
    value=type(record).objects.filter(pk=record.pk).values().get()
    return hashlib.sha256(json.dumps(value,cls=DjangoJSONEncoder,sort_keys=True).encode()).hexdigest()


def issue(user,sources):
    refs=[]
    for source in sources:
        kind=source['kind'];key=source['record_id']
        if kind not in MODELS or any(ref['kind']==kind and ref['id']==key for ref in refs):continue
        record=MODELS[kind].objects.filter(pk=key).first()
        if record:refs.append({'kind':kind,'id':key,'sha256':fingerprint(record)})
        if len(refs)==6:break
    return signing.dumps({'user':user.pk,'role':role_for(user),'refs':refs},salt=SALT,compress=True) if refs else None


def resolve(user,token,question):
    if not isinstance(token,str) or len(token)>4096:raise signing.BadSignature
    payload=signing.loads(token,salt=SALT,max_age=600)
    if payload['user']!=user.pk or payload['role']!=role_for(user):raise signing.BadSignature
    from .ai_agent import IDENTIFIER
    if not FOLLOWUP.search(question.strip()) or IDENTIFIER.search(question):return []
    refs=payload['refs']
    for ref in refs:
        model=MODELS.get(ref['kind'])
        record=model.objects.filter(pk=ref['id']).first() if model else None
        if record is None or fingerprint(record)!=ref['sha256']:raise signing.BadSignature
    return refs
