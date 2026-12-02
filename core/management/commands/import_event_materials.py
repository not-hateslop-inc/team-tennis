"""사람이 원본 화면에서 확인한 로컬 스냅샷만 등록한다. 네트워크 요청/관계 추론은 하지 않는다."""
import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from core.accounting_import import create_or_verify
from core.models import ActionItem, Document, Event, FinanceRecord, Role
from core.permissions import role_for


IMPORTER='notion-visible-snapshot/v1'


def source_date(value):
    if value is None:
        return None
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value:
        raise ValueError('ISO 날짜가 아닙니다.')
    return parsed


def source_url(value):
    parts=urlsplit(value)
    host=parts.hostname or ''
    if (parts.scheme!='https' or parts.username or parts.password
            or not (host.endswith('.notion.site') or host in ('www.notion.so','notion.so'))):
        raise CommandError('확인된 Notion HTTPS 출처가 필요합니다.')
    return value


def text(value):
    if not isinstance(value,str) or not value.strip():
        raise CommandError('필수 원본 문자열이 없습니다.')
    return value


class Command(BaseCommand):
    help='확인한 행사·운영 문서·명시된 연결과 후속 조치를 로컬 JSON에서 등록합니다.'

    def add_arguments(self,parser):
        parser.add_argument('--source',type=Path,default=settings.BASE_DIR/'docs/data/operations-confirmed.json')
        parser.add_argument('--dry-run',action='store_true')
        for role in Role.values:
            parser.add_argument(f'--{role}-assignee')

    def handle(self,*args,**options):
        try:
            raw=options['source'].read_bytes()
            payload=json.loads(raw)
            if payload['version']!=1:
                raise ValueError('지원하지 않는 스냅샷 버전')
            digest=sha256(raw).hexdigest()
            with transaction.atomic():
                result=self.register(payload,options,digest)
                if options['dry_run']: transaction.set_rollback(True)
        except (OSError,UnicodeError,ValueError,TypeError,KeyError,ObjectDoesNotExist,ValidationError,IntegrityError) as exc:
            raise CommandError('원본 스냅샷 누락·형식·ID 검증 실패. 전체 등록을 취소했습니다.') from exc
        self.stdout.write(self.style.SUCCESS(result+(' · DB 변경 없음' if options['dry_run'] else ' · 사용자·기존 검토 상태 보존')))

    def register(self,payload,options,digest):
        events=payload['events']; documents=payload['documents']
        if not events or not documents:
            raise CommandError('행사와 문서 원본이 필요합니다.')
        if len({r['id'] for r in events})!=len(events) or len({r['id'] for r in documents})!=len(documents):
            raise CommandError('원본 ID 중복으로 전체 등록을 취소했습니다.')
        reference=f"{options['source'].name} (sha256:{digest})"
        event_map={}
        for row in events:
            key=text(row['id'])
            if not re.fullmatch(r'EVT-\d+',key) or not isinstance(row['metadata'],dict) or row['metadata'].get('EVT-ID')!=key:
                raise CommandError('원본 EVT-ID가 필요합니다.')
            old=Event.objects.filter(pk=key).first()
            metadata={'importer':IMPORTER,'snapshot_sha256':digest,'notion':row['metadata']}
            if old and old.source_metadata:
                if old.source_metadata.get('snapshot_sha256')!=digest:
                    raise CommandError('등록된 행사 원본 버전과 충돌합니다.')
                if 'accounting_origin' in old.source_metadata:
                    metadata['accounting_origin']=old.source_metadata['accounting_origin']
            elif old:
                if (old.title!=key or old.event_date is not None or old.status is not None or old.source_url
                        or '(관련 일정 ID)' not in (old.source_reference or '')
                        or not FinanceRecord.objects.filter(event=old).exclude(source_type='demo_claim').exists()):
                    raise CommandError('기존 행사와 충돌합니다. 가상·수동 자료를 덮어쓰지 않습니다.')
                metadata['accounting_origin']={name:(getattr(old,name).isoformat() if isinstance(getattr(old,name),date) else getattr(old,name))
                    for name in ('title','event_date','status','source_url','source_reference','as_of')}
            fields={'title':text(row['title']),'event_date':source_date(row['event_date']),
                'status':row['status'],'source_url':source_url(row['source_url']),
                'source_reference':reference+'#events/'+key,'as_of':None,'source_metadata':metadata}
            if old and not old.source_metadata:
                for name,value in fields.items(): setattr(old,name,value)
                old.full_clean(); old.save()
            else:
                create_or_verify(Event,key,fields)
            event_map[key]=Event.objects.get(pk=key)
        for row in documents:
            key=text(row['id']); metadata=row['metadata']
            if not isinstance(metadata,dict):
                raise CommandError('문서 원본 속성 객체가 필요합니다.')
            if metadata.get('문서 ID')!=key or metadata.get('담당 부서')!='운영·기획부':
                raise CommandError('운영 문서의 원본 ID·부서가 일치하지 않습니다.')
            if metadata.get('문서 유형') is not None and not isinstance(metadata['문서 유형'],str):
                raise CommandError('문서 유형 형식을 확인하세요.')
            body=row['body']
            if body is not None: text(body)
            fields={'title':text(row['title']),'department':'operations','document_date':source_date(row['document_date']),
                'status':row['status'],'source_url':source_url(row['source_url']),
                'source_reference':reference+'#documents/'+key,'as_of':None,'body':body,
                'source_metadata':dict(metadata,importer=IMPORTER,snapshot_sha256=digest)}
            existing=Document.objects.filter(pk=key).first()
            completion=existing.source_metadata.get('body_completion') if existing else None
            if completion and body is None:
                if sha256((existing.body or '').encode()).hexdigest()!=completion['body_sha256']:
                    raise CommandError('추가 등록한 본문이 변경됐습니다.')
                fields.update(body=existing.body,source_url=completion['source_url'],
                    source_metadata=dict(fields['source_metadata'],body_completion=completion))
            create_or_verify(Document,key,fields)
            document=Document.objects.get(pk=key)
            for event_id in row['event_ids']:
                event=event_map[event_id]
                if metadata.get('관련 행사')!=event.title or metadata.get('event_source_url')!=event.source_url:
                    raise CommandError('원본 관련 행사 속성과 EVT-ID 대조가 일치하지 않습니다.')
                document.events.add(event)
        for link in payload['links']:
            evidence=Document.objects.get(pk=link['evidence_document_id'])
            target=Document.objects.get(pk=link['document_id'])
            excerpt=text(link['excerpt'])
            if (not evidence.events.filter(pk=link['event_id']).exists() or not evidence.body
                    or excerpt not in evidence.body or target.pk not in excerpt):
                raise CommandError('문서 연결의 명시적 원문 근거가 없습니다.')
            target.events.add(event_map[link['event_id']])
        for row in payload['actions']:
            source=Document.objects.get(pk=row['source_document_id'])
            excerpt=text(row['source_excerpt']); description=text(row['description']); person=text(row['source_assignee'])
            role=row['assigned_role']
            if (role not in Role.values or not source.events.filter(pk=row['event_id']).exists()
                    or not source.body or excerpt not in source.body or description not in excerpt or person not in excerpt):
                raise CommandError('후속 조치·원문 담당자·행사 연결의 근거가 없습니다.')
            assignee=None
            if username:=options.get(role+'_assignee'):
                assignee=get_user_model().objects.get(username=username)
                if role_for(assignee)!=role or assignee.get_full_name()!=person:
                    raise CommandError('승인 역할·원문 담당자 이름과 배정 계정이 일치하지 않습니다.')
            matches=ActionItem.objects.filter(event_id=row['event_id'],source_document=source,description=description)
            if matches.count()>1:
                raise CommandError('확인 사항의 중복 근거를 검토하세요.')
            if existing:=matches.first():
                if (existing.source_excerpt!=excerpt or existing.assigned_role!=role
                        or (assignee and existing.assignee_id!=assignee.pk)):
                    raise CommandError('기존 확인 사항·담당자를 자동 변경하지 않습니다.')
            else:
                action=ActionItem(event=event_map[row['event_id']],source_document=source,description=description,
                    source_excerpt=excerpt,assigned_role=role,assignee=assignee)
                action.full_clean();action.save()
        return f'원본 행사 {len(events)}건 · 운영 문서 {len(documents)}건 · 명시 연결 {len(payload["links"])}건 · 후속 조치 {len(payload["actions"])}건'
