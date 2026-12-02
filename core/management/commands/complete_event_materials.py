"""이미 확인한 원본 속성은 보존하고 비어 있던 본문·제목만 보강한다."""
import json
import re
from hashlib import sha256
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.management.commands.import_event_materials import IMPORTER, source_url, text
from core.models import Document, Event, FinanceRecord


class Command(BaseCommand):
    help='확인한 추가 본문과 명시적 행사 제목·관계를 등록합니다. 기존 내용·검토는 덮어쓰지 않습니다.'

    def add_arguments(self, parser):
        parser.add_argument('--source',type=Path,default=settings.BASE_DIR/'docs/data/operations-bodies-confirmed.json')
        parser.add_argument('--dry-run',action='store_true')

    def handle(self,*args,**options):
        try:
            raw=options['source'].read_bytes(); payload=json.loads(raw)
            if payload['version']!=1: raise ValueError('지원하지 않는 버전')
            digest=sha256(raw).hexdigest()
            with transaction.atomic():
                self.register(payload,digest,options['source'].name)
                if options['dry_run']: transaction.set_rollback(True)
        except (OSError,UnicodeError,ValueError,TypeError,KeyError,ObjectDoesNotExist,ValidationError) as exc:
            raise CommandError('추가 원본 누락·형식·대조 실패. 전체 등록을 취소했습니다.') from exc
        self.stdout.write(self.style.SUCCESS('추가 원본 검증 완료 · '+('DB 변경 없음' if options['dry_run'] else '본문·제목 보강, 기존 검토·사용자 보존')))

    def register(self,payload,digest,filename):
        rows=payload['documents']
        if not rows or len({r['id'] for r in rows})!=len(rows):
            raise CommandError('본문 목록이 비었거나 ID가 중복됩니다.')
        for row in rows:
            doc=Document.objects.get(pk=row['id'])
            body=text(row['body']); url=source_url(row['source_url'])
            page_id=text(row['notion_id']).replace('-','')
            if (not re.fullmatch('[a-f0-9]{32}',page_id) or page_id not in url
                    or doc.source_metadata.get('notion_id','').replace('-','')!=page_id
                    or doc.source_metadata.get('importer')!=IMPORTER
                    or doc.department!='operations' or doc.title!=row['title']
                    or not body.startswith('문서 ID: '+doc.pk+' ·')):
                raise CommandError('본문의 문서 ID·제목·원본 페이지가 기존 자료와 다릅니다.')
            completion={'snapshot_sha256':digest,'body_sha256':sha256(body.encode()).hexdigest(),
                        'source_url':url,'source_reference':filename+'#documents/'+doc.pk}
            previous=doc.source_metadata.get('body_completion')
            if previous:
                completion['previous_source_url']=previous.get('previous_source_url')
                if previous!=completion or doc.body!=body or doc.source_url!=url:
                    raise CommandError('기존 추가 본문·출처와 충돌합니다.')
            elif doc.body is not None:
                raise CommandError('이미 존재하는 본문을 덮어쓰지 않습니다.')
            else:
                completion['previous_source_url']=doc.source_url
                doc.body=body;doc.source_url=url
                doc.source_metadata=dict(doc.source_metadata,body_completion=completion)
                doc.full_clean();doc.save(update_fields=['body','source_url','source_metadata'])
        event_rows=payload.get('events',[])
        if len({r['id'] for r in event_rows})!=len(event_rows):
            raise CommandError('행사 ID가 중복됩니다.')
        for row in event_rows:
            doc=self.evidence(row)
            key=text(row['id']);title=text(row['title'])
            if not re.fullmatch(r'EVT-\d+',key) or key not in row['excerpt'] or title not in row['excerpt']:
                raise CommandError('같은 원문 구절의 행사 ID·제목이 필요합니다.')
            event=Event.objects.get(pk=key)
            proof={'document_id':doc.pk,'excerpt':row['excerpt'],'snapshot_sha256':digest}
            if event.source_metadata.get('event_evidence'):
                if event.source_metadata['event_evidence']!=proof or event.title!=title:
                    raise CommandError('기존 행사 제목 근거와 충돌합니다.')
            else:
                if (event.title!=key or event.status is not None or event.event_date is not None
                        or event.source_url or event.source_metadata
                        or '(관련 일정 ID)' not in (event.source_reference or '')
                        or not FinanceRecord.objects.filter(event=event).exclude(source_type='demo_claim').exists()):
                    raise CommandError('회계의 빈 행사만 보강할 수 있습니다.')
                origin={name:(getattr(event,name).isoformat() if hasattr(getattr(event,name),'isoformat') else getattr(event,name))
                        for name in ('title','event_date','status','source_url','source_reference','as_of')}
                event.title=title;event.source_url=doc.source_url;event.as_of=None
                event.source_reference=doc.source_reference
                event.source_metadata={'importer':IMPORTER,'accounting_origin':origin,'event_evidence':proof}
                event.full_clean();event.save()
            doc.events.add(event)
        for row in payload.get('links',[]):
            doc=self.evidence(row)
            event=Event.objects.get(pk=row['event_id'])
            if event.pk not in row['excerpt'] and not doc.events.filter(pk=event.pk).exists():
                raise CommandError('행사 연결 근거가 없습니다.')
            target=Document.objects.get(pk=row['document_id'])
            if target.pk!=doc.pk and target.pk not in row['excerpt']:
                raise CommandError('대상 자료 ID가 원문에 없습니다.')
            target.events.add(event)

    @staticmethod
    def evidence(row):
        doc=Document.objects.get(pk=row['evidence_document_id'])
        if not doc.body or text(row['excerpt']) not in doc.body:
            raise CommandError('명시된 원문 구절이 없습니다.')
        return doc
