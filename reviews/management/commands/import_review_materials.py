import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reviews.models import Document, EventDocument, ReviewAction, ReviewEvent


DOCUMENT_FIELDS = {
    'title', 'department', 'document_date', 'session_date', 'status',
    'source_url', 'source_as_of', 'summary', 'summary_source',
}
OPTIONAL_NULL = {'document_date', 'session_date', 'status', 'source_url', 'source_as_of'}
LINK_FIELDS = {'relation', 'relation_evidence'}
REQUIRED_FIELDS = {'id', 'title', 'department'}
SUPPORTED_FIELDS = DOCUMENT_FIELDS | LINK_FIELDS | {'id'}
ACTION_FIELDS = {'demo_key', 'source_document_id', 'source_excerpt', 'source_assignee'}


class Command(BaseCommand):
    help = '검토한 운영·교육 문서와 행사 연결 근거를 로컬 DB에 등록합니다.'

    def add_arguments(self, parser):
        parser.add_argument('event_id')
        parser.add_argument('materials_file', type=Path)
        parser.add_argument('--check', action='store_true', help='DB에 남기지 않고 입력을 검증합니다.')

    @transaction.atomic
    def handle(self, *args, **options):
        event_id = options['event_id']
        try:
            event = ReviewEvent.objects.get(pk=event_id)
        except ReviewEvent.DoesNotExist as error:
            raise CommandError(f'{event_id} 행사를 먼저 등록하세요.') from error

        try:
            payload = json.loads(options['materials_file'].read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as error:
            raise CommandError('자료 목록을 읽을 수 없습니다. UTF-8 JSON 파일을 확인하세요.') from error
        actions = []
        if isinstance(payload, dict) and payload.keys() <= {'documents', 'actions'}:
            rows = payload.get('documents')
            actions = payload.get('actions', [])
        else:
            rows = payload
        if not isinstance(rows, list) or not isinstance(actions, list):
            raise CommandError('문서 배열 또는 documents와 actions 배열을 가진 JSON 객체가 필요합니다.')

        seen = set()
        for index, row in enumerate(rows, start=1):
            try:
                self.import_material(row, event, seen)
            except ValidationError as error:
                raise CommandError(f'{index}번째 자료: {" ".join(error.messages)}') from error

        seen_actions = set()
        for index, row in enumerate(actions, start=1):
            try:
                self.import_action_evidence(row, event, seen_actions)
            except ValidationError as error:
                raise CommandError(f'{index}번째 확인 사항: {" ".join(error.messages)}') from error

        if options['check']:
            transaction.set_rollback(True)
            result = '검증'
        else:
            result = '등록'
        self.stdout.write(self.style.SUCCESS(f'{event_id} 자료 {len(rows)}건과 확인 사항 근거 {len(actions)}건 {result} 완료'))

    def import_material(self, row, event, seen):
        if not isinstance(row, dict) or not REQUIRED_FIELDS <= row.keys():
            raise ValidationError('id, title, department가 포함된 JSON 객체가 필요합니다.')
        if row.keys() - SUPPORTED_FIELDS:
            raise ValidationError('지원하지 않는 필드가 있습니다.')
        for field, value in row.items():
            if not isinstance(value, str) and not (value is None and field in OPTIONAL_NULL):
                raise ValidationError(f'{field}에는 문자열 또는 허용된 null을 입력하세요.')

        document_id = row['id']
        for field in REQUIRED_FIELDS:
            if not row[field].strip() or row[field] != row[field].strip():
                raise ValidationError(f'{field}은 앞뒤 공백이 없는 값으로 입력하세요.')
        if document_id in seen:
            raise ValidationError(f'문서 ID가 중복됩니다. {document_id}')
        seen.add(document_id)

        document = Document.objects.filter(pk=document_id).first() or Document(pk=document_id)
        for field in DOCUMENT_FIELDS & row.keys():
            value = row[field]
            setattr(document, field, (value or None) if field in OPTIONAL_NULL else value)
        document.full_clean()
        if 'summary' in row and document.summary and not document.summary_source.strip():
            raise ValidationError('열람용 정리를 등록할 때는 summary_source에 근거를 입력하세요.')
        document.save()

        link = EventDocument.objects.filter(event=event, document=document).first()
        if link is None:
            link = EventDocument(event=event, document=document)
        for field in LINK_FIELDS & row.keys():
            setattr(link, field, row[field])
        link.full_clean()
        link.save()

    def import_action_evidence(self, row, event, seen):
        if not isinstance(row, dict) or not ACTION_FIELDS <= row.keys():
            raise ValidationError('demo_key, source_document_id, source_excerpt, source_assignee가 필요합니다.')
        if row.keys() - ACTION_FIELDS - {'clear_demo_assignment'}:
            raise ValidationError('지원하지 않는 확인 사항 필드가 있습니다.')
        if any(not isinstance(row[field], str) or not row[field].strip() for field in ACTION_FIELDS):
            raise ValidationError('확인 사항의 ID, 근거, 담당자 이름은 비어 있지 않은 문자열이어야 합니다.')
        if not isinstance(row.get('clear_demo_assignment', False), bool):
            raise ValidationError('clear_demo_assignment에는 true 또는 false를 입력하세요.')

        key = row['demo_key']
        if key in seen:
            raise ValidationError('같은 확인 사항이 중복됩니다.')
        seen.add(key)
        try:
            action = ReviewAction.objects.get(event=event, demo_key=key)
        except ReviewAction.DoesNotExist as error:
            raise ValidationError('같은 행사에 확인 사항을 먼저 등록하세요.') from error
        evidence = EventDocument.objects.filter(
            event=event, document_id=row['source_document_id'], relation=EventDocument.Relation.VERIFIED,
        ).first()
        if evidence is None:
            raise ValidationError('같은 행사에서 확인된 문서만 근거로 등록할 수 있습니다.')

        fields = ['evidence', 'source_excerpt', 'source_assignee']
        if row.get('clear_demo_assignment') and not action.evidence_id and not action.source_assignee:
            action.assignee = None
            fields.append('assignee')
        action.evidence = evidence
        action.source_excerpt = row['source_excerpt']
        action.source_assignee = row['source_assignee']
        action.full_clean()
        action.save(update_fields=fields)
