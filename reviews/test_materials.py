import json
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .models import Document, EventDocument, ReviewAction, ReviewEvent
from .views import event_documents


class MaterialImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.event = ReviewEvent.objects.create(id='EVT-015', title='테스트 행사')

    def import_rows(self, *rows, **options):
        self.import_payload(rows, **options)

    def import_payload(self, payload, **options):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'materials.json'
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            call_command('import_review_materials', self.event.pk, str(path), stdout=StringIO(), **options)

    def record(self, **values):
        return {
            'id': 'OPS-TEST',
            'title': '운영 회고',
            'department': 'operations',
            'source_url': 'https://example.test/retrospective',
            **values,
        }

    def test_check_rolls_back_and_repeat_import_keeps_review_data(self):
        record = self.record(
            document_date='2026-11-26',
            status=None,
            summary='발표 자료 확인을 후속 업무로 기록했습니다.',
            summary_source='운영 회고의 후속 업무 문단',
            relation='verified',
            relation_evidence='행사 레코드 EVT-015의 운영 문서 관계 필드',
        )
        self.import_rows(record, check=True)
        self.assertFalse(Document.objects.exists())
        self.assertFalse(EventDocument.objects.exists())

        self.import_rows(record)
        link = event_documents(self.event.pk).get()
        action = ReviewAction.objects.create(
            event=self.event, evidence=link, description='발표 자료 확인', review_status='confirmed',
        )
        self.import_rows(self.record())
        updated = event_documents(self.event.pk).get()
        self.assertEqual(updated.pk, link.pk)
        self.assertEqual(updated.relation_evidence, record['relation_evidence'])
        self.assertEqual(updated.document.document_date, date(2026, 11, 26))
        self.assertIsNone(updated.document.status)
        self.assertEqual(updated.document.summary_source, record['summary_source'])
        action.refresh_from_db()
        self.assertEqual(action.review_status, 'confirmed')
        self.assertEqual(action.evidence_id, link.pk)

    def test_rejects_missing_evidence_without_applying_other_rows(self):
        candidate = self.record(id='OPS-CANDIDATE')
        with self.assertRaisesMessage(CommandError, '연결 확인의 근거'):
            self.import_rows(candidate, self.record(relation='verified', relation_evidence='   '))
        self.assertFalse(Document.objects.exists())
        self.assertFalse(EventDocument.objects.exists())

    def test_requires_a_summary_source_and_limits_data_to_document_fields(self):
        with self.assertRaisesMessage(CommandError, 'summary_source'):
            self.import_rows(self.record(summary='근거가 표시되지 않은 요약'))
        with self.assertRaisesMessage(CommandError, '지원하지 않는 필드'):
            self.import_rows(self.record(assignee_id='22'))
        self.assertFalse(Document.objects.exists())

    def test_default_relationship_is_candidate(self):
        self.import_rows(self.record())
        self.assertFalse(event_documents(self.event.pk).exists())
        self.assertEqual(event_documents(self.event.pk, verified_only=False).get().relation, 'candidate')

    def test_attach_action_evidence_preserves_status_and_clears_old_demo_assignment_once(self):
        users = get_user_model().objects
        old_assignee = users.create_user(username='reviewer')
        education_assignee = users.create_user(username='educator')
        action = ReviewAction.objects.create(
            event=self.event, description='환경 점검', assignee=old_assignee,
            review_status='confirmed', demo_key='evt-015-environment-check',
        )
        record = self.record(relation='verified', relation_evidence='EVT-015 관계 필드에서 확인')
        payload = {'documents': [record], 'actions': [{
            'demo_key': action.demo_key,
            'source_document_id': record['id'],
            'source_excerpt': '검증용 기술 점검 근거',
            'source_assignee': '김헤슬',
            'clear_demo_assignment': True,
        }]}
        self.import_payload(payload)
        action.refresh_from_db()
        self.assertEqual(action.source_document.pk, record['id'])
        self.assertEqual(action.source_assignee, '김헤슬')
        self.assertEqual(action.review_status, 'confirmed')
        self.assertIsNone(action.assignee_id)

        call_command(
            'seed_review_demo', assignee=old_assignee.get_username(),
            education_assignee=education_assignee.get_username(), stdout=StringIO(),
        )
        self.import_payload(payload)
        action.refresh_from_db()
        self.assertEqual(action.assignee_id, education_assignee.pk)
        self.assertEqual(action.review_status, 'confirmed')

    def test_rejects_candidate_as_action_evidence(self):
        action = ReviewAction.objects.create(event=self.event, description='환경 점검', demo_key='test-action')
        record = self.record()
        with self.assertRaisesMessage(CommandError, '같은 행사에서 확인된 문서만'):
            self.import_payload({'documents': [record], 'actions': [{
                'demo_key': action.demo_key,
                'source_document_id': record['id'],
                'source_excerpt': '근거 후보',
                'source_assignee': '김헤슬',
            }]})
        action.refresh_from_db()
        self.assertIsNone(action.evidence_id)
        self.assertFalse(Document.objects.exists())
