import csv
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .models import ActionItem, Document, Event, Profile, RecruitmentRecord


class LocalMaterialsTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.documents = self.root / '교육·지식 문서'
        self.sessions = self.root / '정기 교육 세션'
        self.documents.mkdir()
        self.sessions.mkdir()
        self.doc = self.documents / ('예시 ' + 'a' * 32 + '.md')
        self.doc.write_text('# 교육 문서\n\n담당 부서: 교육·지식관리부\n작성일: 2026년 11월 20일\n\nEVT-015라는 문자열만으로 연결하지 않는다. <script>literal</script>', encoding='utf-8')
        self.session = self.sessions / ('예시 세션 ' + 'b' * 32 + '.md')
        self.session.write_text('# 교육 세션\n\n담당 부서: 교육·지식관리부\nEDU-ID: EDU-2026-H2-01\n작성일: 2026년 11월 20일\n상태: 예정\n\n초안 본문', encoding='utf-8')
        self.csv = self.root / 'recruitment.csv'
        self.fields = ['지원자 ID', '지원 분야', '담당 부서', 'EVT-ID', '최종 결과']
        self.row = {'지원자 ID': 'APP-SYNTHETIC', '지원 분야': '가상 분야', '담당 부서': '운영·기획부', 'EVT-ID': 'EVT-015', '최종 결과': ''}
        self.write_csv([self.row])

    def write_csv(self, rows):
        with self.csv.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=self.fields)
            writer.writeheader()
            writer.writerows(rows)

    def run_import(self, **options):
        output = StringIO()
        call_command('import_local_materials', education_root=self.root, recruitment_source=self.csv, stdout=output, **options)
        return output.getvalue()

    def test_import_preserves_original_ids_body_nulls_and_unconfirmed_relations(self):
        original = self.doc.read_bytes()
        self.run_import()
        self.assertEqual(Document.objects.count(), 2)
        self.assertEqual(Document.objects.get(pk='a' * 32).body, self.doc.read_text(encoding='utf-8'))
        self.assertEqual(self.doc.read_bytes(), original)
        self.assertIsNone(Document.objects.get(pk='a' * 32).status)
        self.assertIsNone(Document.objects.get(pk='a' * 32).as_of)
        self.assertEqual(Document.objects.get(pk='EDU-2026-H2-01').status, '예정')
        self.assertFalse(Event.objects.exists())
        self.assertFalse(Document.events.through.objects.exists())
        record = RecruitmentRecord.objects.get(pk='APP-SYNTHETIC')
        self.assertIsNone(record.status)
        self.assertIsNone(json.loads(record.detail)['최종 결과'])
        self.assertEqual(json.loads(record.detail)['EVT-ID'], 'EVT-015')

    def test_rerun_preserves_service_review_and_users(self):
        self.run_import()
        user = get_user_model().objects.create_user('keep')
        Profile.objects.create(user=user, role='education')
        event = Event.objects.create(id='EVT-KEEP', title='보존')
        action = ActionItem.objects.create(event=event, review_status='dismissed', description='보존 검토')
        self.assertIn('신규 0건', self.run_import())
        self.assertEqual(Document.objects.count(), 2)
        action.refresh_from_db()
        self.assertEqual(action.review_status, 'dismissed')
        self.assertTrue(get_user_model().objects.filter(pk=user.pk).exists())

    def test_dry_run_has_no_side_effects(self):
        self.run_import(dry_run=True)
        self.assertFalse(Document.objects.exists())
        self.assertFalse(RecruitmentRecord.objects.exists())

    def test_conflict_rolls_back_whole_batch(self):
        RecruitmentRecord.objects.create(id='APP-SYNTHETIC', title='기존 출처', detail='보존')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Document.objects.exists())
        self.assertEqual(RecruitmentRecord.objects.get().detail, '보존')

    def test_missing_body_duplicate_id_and_invalid_metadata_are_rejected(self):
        self.session.unlink()
        with self.assertRaises(CommandError):
            self.run_import()
        self.session.write_text('# 오류\n\n담당 부서: 운영·기획부\nEDU-ID: EDU-2026-H2-01', encoding='utf-8')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Document.objects.exists())
        self.session.write_text('# 세션\n\n담당 부서: 교육·지식관리부\nEDU-ID: EDU-2026-H2-01\n작성일: 날짜 미확인', encoding='utf-8')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(RecruitmentRecord.objects.exists())

    def test_duplicate_or_missing_csv_does_not_partially_register_documents(self):
        self.write_csv([self.row, self.row])
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Document.objects.exists())
        self.csv.unlink()
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Document.objects.exists())
