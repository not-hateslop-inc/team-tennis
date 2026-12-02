"""직접 만든 최소 XLSX로 검증한다. 원본 행·원본 파일은 테스트에 포함하지 않는다."""
from datetime import date
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import Workbook, load_workbook

from .models import ActionItem, Event, FinanceRecord, Profile, Role


class AccountingImportTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / 'synthetic.xlsx'
        self.make_source()

    def make_source(self):
        book = Workbook()
        book.remove(book.active)
        budget = book.create_sheet('예산')
        budget.append([])
        budget.cell(7, 1, '반기')
        budget.cell(7, 2, '기준일')
        budget.cell(8, 1, '2026-H2')
        budget.cell(8, 2, date(2026, 11, 26))
        headers = {
            '예산': (16, ['예산 ID', '반기', '사용 부서', '편성액']),
            '정산요청': (6, ['정산 ID', '관련 일정 ID', '요청 부서', '요청액', '승인액', '예산 ID', '상태', '연결 거래 ID', '지급일', '지급 예정일', '증빙 참조']),
            '지급예정': (6, ['지급예정 ID', '관련 일정 ID', '요청 부서', '예정액', '승인액', '예산 ID', '상태', '연결 거래 ID', '지급일', '지급 예정일', '증빙 참조']),
            '거래내역': (6, ['거래 ID', '관련 일정 ID', '업무 부서', '금액', '거래일', '입출금 구분', '예산 ID', '원천 유형', '원천 ID', '증빙 참조']),
        }
        for name, (number, labels) in headers.items():
            sheet = book[name] if name in book.sheetnames else book.create_sheet(name)
            for column, label in enumerate(labels, 1):
                sheet.cell(number, column, label)
        budget.append(['BUD-SYNTH-OPS', '2026-H2', '운영·기획부', 123456])
        book['정산요청'].append(['CLM-2026-H2-002', 'EVT-015', '운영·기획부', 12345, 12345, 'BUD-SYNTH-OPS', '승인', None, None, date(2026, 11, 27), 'SYNTH-RECEIPT'])
        book['정산요청'].append(['CLM-SYNTH-PAID', 'EVT-015', '운영·기획부', 70, 70, 'BUD-SYNTH-OPS', '지급 완료', 'TXN-SYNTH-PAID', date(2026, 11, 20), None, None])
        book['지급예정'].append(['PAY-SYNTH', 'EVT-015', '운영·기획부', 80, 80, 'BUD-SYNTH-OPS', '지급 완료', 'TXN-SYNTH-PAY', date(2026, 11, 21), None, None])
        book['거래내역'].append(['TXN-SYNTH-PAID', 'EVT-015', '운영·기획부', 70, date(2026, 11, 20), '출금', 'BUD-SYNTH-OPS', '정산', 'CLM-SYNTH-PAID', None])
        book['거래내역'].append(['TXN-SYNTH-PAY', 'EVT-015', '운영·기획부', 80, date(2026, 11, 21), '출금', 'BUD-SYNTH-OPS', '직접 지급', 'PAY-SYNTH', None])
        book['거래내역'].append(['TXN-SYNTH-INCOME', 'EVT-015', '운영·기획부', 90, date(2026, 11, 22), '입금', None, '수입', None, None])
        book.save(self.source)
        book.close()

    def edit(self, callback):
        book = load_workbook(self.source)
        callback(book)
        book.save(self.source)
        book.close()

    def run_import(self, **options):
        output = StringIO()
        call_command('import_accounting', source=self.source, stdout=output, **options)
        return output.getvalue()

    def assert_rejected_without_rows(self):
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Event.objects.exists())
        self.assertFalse(FinanceRecord.objects.exists())

    def test_normal_import_preserves_ids_types_dates_sources_and_null_event_metadata(self):
        before = sha256(self.source.read_bytes()).hexdigest()
        self.run_import()
        self.assertEqual(sha256(self.source.read_bytes()).hexdigest(), before)
        event = Event.objects.get(pk='EVT-015')
        self.assertEqual(event.title, 'EVT-015')
        self.assertIsNone(event.status)
        self.assertIsNone(event.event_date)
        record = FinanceRecord.objects.get(pk='CLM-2026-H2-002')
        self.assertEqual(record.amount_krw, 12345)
        self.assertEqual(record.status, '승인')
        self.assertEqual(record.department, 'operations')
        self.assertEqual(record.budget_id, 'BUD-SYNTH-OPS')
        self.assertEqual(record.as_of, date(2026, 11, 26))
        self.assertIn('정산요청!A7', record.source_reference)
        details = record.source_details
        self.assertEqual(details['workbook_sha256'], before)
        self.assertEqual(details['source_department'], '운영·기획부')
        self.assertEqual(details['approved_amount_krw'], 12345)
        self.assertEqual(details['scheduled_payment_date'], '2026-11-27')
        self.assertEqual(details['payment_status'], 'unpaid')
        self.assertIsNone(details['payment_date'])
        self.assertIsNone(details['transaction'])
        self.assertEqual(details['budget']['amount_krw'], 123456)
        self.assertEqual(FinanceRecord.objects.get(pk='CLM-SYNTH-PAID').source_details['payment_status'], 'paid')

    def test_requests_budgets_transactions_are_not_duplicate_money_rows(self):
        self.run_import()
        self.assertEqual(set(FinanceRecord.objects.values_list('pk', flat=True)), {'CLM-2026-H2-002', 'CLM-SYNTH-PAID', 'PAY-SYNTH', 'TXN-SYNTH-INCOME'})
        expenses = FinanceRecord.objects.exclude(source_type='transaction')
        self.assertEqual(sum(r.amount_krw for r in expenses), 12345 + 70 + 80)
        paid = [r.source_details['transaction'] for r in expenses if r.source_details['payment_status'] == 'paid']
        self.assertEqual(sum(t['amount_krw'] for t in paid), 150)
        self.assertEqual({t['id'] for t in paid}, {'TXN-SYNTH-PAID', 'TXN-SYNTH-PAY'})

    def test_rerun_preserves_users_reviews_and_metadata(self):
        self.run_import()
        user = get_user_model().objects.create_user('local-user')
        Profile.objects.create(user=user, role='operations')
        action = ActionItem.objects.create(event_id='EVT-015', description='별도 서비스 검토', review_status='confirmed', assignee=user, assigned_role='operations')
        original = list(FinanceRecord.objects.order_by('pk').values())
        self.assertIn('신규 객체 0건', self.run_import())
        self.assertEqual(list(FinanceRecord.objects.order_by('pk').values()), original)
        action.refresh_from_db()
        self.assertEqual(action.review_status, 'confirmed')
        self.assertEqual(action.assignee_id, user.pk)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_dry_run_and_new_objects_are_rolled_back(self):
        self.assertIn('DB 변경 없음', self.run_import(dry_run=True))
        self.assertFalse(Event.objects.exists())
        self.assertFalse(FinanceRecord.objects.exists())

    def test_missing_file_and_invalid_workbook(self):
        self.source.unlink()
        self.assert_rejected_without_rows()
        self.source.write_bytes(b'not an xlsx')
        self.assert_rejected_without_rows()

    def test_missing_sheet_column_primary_claim_and_budget(self):
        for mutation in (
            lambda w: w.remove(w['지급예정']),
            lambda w: setattr(w['정산요청']['D6'], 'value', '잘못된 열'),
            lambda w: w['정산요청'].delete_rows(7),
            lambda w: w['예산'].delete_rows(17),
            lambda w: setattr(w['정산요청']['F7'], 'value', None),
        ):
            with self.subTest(mutation=mutation):
                self.make_source()
                self.edit(mutation)
                self.assert_rejected_without_rows()

    def test_duplicate_source_ids_are_rejected(self):
        self.edit(lambda w: w['정산요청'].append([c.value for c in w['정산요청'][7]]))
        self.assert_rejected_without_rows()

    def test_seed_and_real_import_reject_each_other_without_overwrite(self):
        call_command('seed_demo', stdout=StringIO())
        before = list(FinanceRecord.objects.order_by('pk').values())
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertEqual(list(FinanceRecord.objects.order_by('pk').values()), before)

    def test_seed_cannot_write_into_real_event(self):
        self.run_import()
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(FinanceRecord.objects.filter(source_type='demo_claim').exists())

    def test_existing_event_and_record_conflicts_roll_back_whole_import(self):
        event = Event.objects.create(id='EVT-015', title='별도 출처')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertEqual(Event.objects.get().title, '별도 출처')
        self.assertFalse(FinanceRecord.objects.exists())
        event.delete()
        FinanceRecord.objects.create(id='PAY-SYNTH', department='education', amount_krw=999, source_type='other')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertFalse(Event.objects.exists())
        self.assertEqual(FinanceRecord.objects.count(), 1)
        self.assertEqual(FinanceRecord.objects.get().amount_krw, 999)

    def test_changed_existing_snapshot_is_not_updated(self):
        self.run_import()
        record = FinanceRecord.objects.get(pk='CLM-2026-H2-002')
        self.edit(lambda w: setattr(w['정산요청']['D7'], 'value', 321))
        with self.assertRaises(CommandError):
            self.run_import()
        record.refresh_from_db()
        self.assertEqual(record.amount_krw, 12345)

    def test_evidence_id_conflict_cannot_create_duplicate_financial_rows(self):
        FinanceRecord.objects.create(id='TXN-SYNTH-PAID', department='operations', amount_krw=70, source_type='transaction')
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertEqual(FinanceRecord.objects.count(), 1)
        self.assertFalse(Event.objects.exists())

    def test_blank_and_zero_are_preserved_for_requested_approved_and_budget_amounts(self):
        for value in (None, 0):
            with self.subTest(value=value):
                self.make_source()
                def change(w):
                    for cell in ('D7', 'E7'):
                        w['정산요청'][cell] = value
                    w['예산']['D17'] = value
                self.edit(change)
                self.run_import(dry_run=True)
                self.run_import()
                row = FinanceRecord.objects.get(pk='CLM-2026-H2-002')
                self.assertEqual(row.amount_krw, value)
                self.assertEqual(row.source_details['approved_amount_krw'], value)
                self.assertEqual(row.source_details['budget']['amount_krw'], value)
                FinanceRecord.objects.all().delete()
                Event.objects.all().delete()

    def test_unknown_status_stays_null_and_does_not_become_paid(self):
        self.edit(lambda w: setattr(w['정산요청']['G7'], 'value', None))
        self.run_import()
        row = FinanceRecord.objects.get(pk='CLM-2026-H2-002')
        self.assertIsNone(row.status)
        self.assertIsNone(row.source_details['payment_status'])

    def test_invalid_money_department_and_formula_fail_closed(self):
        for sheet, cell, value in (
            ('정산요청', 'D7', 1.5), ('정산요청', 'D7', True), ('정산요청', 'D7', '1,000'),
            ('정산요청', 'D7', '=1+1'), ('정산요청', 'C7', None),
            ('예산', 'C17', '교육·지식관리부'), ('예산', 'B8', date(2026, 11, 27)),
        ):
            with self.subTest(sheet=sheet, cell=cell, value=value):
                self.make_source()
                self.edit(lambda w: setattr(w[sheet][cell], 'value', value))
                self.assert_rejected_without_rows()

    def test_missing_or_inconsistent_payment_evidence_fails_closed(self):
        for mutation in (
            lambda w: w['거래내역'].delete_rows(7),
            lambda w: w['지급예정'].delete_rows(7),
            lambda w: setattr(w['정산요청']['H8'], 'value', None),
            lambda w: setattr(w['정산요청']['H8'], 'value', '=SOME_UNCACHED_LOOKUP()'),
            lambda w: setattr(w['정산요청']['I8'], 'value', None),
            lambda w: setattr(w['정산요청']['E8'], 'value', 71),
            lambda w: setattr(w['정산요청']['G8'], 'value', '승인'),
            lambda w: setattr(w['거래내역']['E7'], 'value', date(2026, 11, 27)),
            lambda w: setattr(w['거래내역']['B7'], 'value', 'EVT-OTHER'),
            lambda w: setattr(w['거래내역']['G7'], 'value', None),
            lambda w: setattr(w['거래내역']['C7'], 'value', '교육·지식관리부'),
            lambda w: w['거래내역'].append(['TXN-SYNTH-EXTRA', 'EVT-015', '운영·기획부', 70, date(2026, 11, 20), '출금', 'BUD-SYNTH-OPS', '정산', 'CLM-SYNTH-PAID']),
        ):
            with self.subTest(mutation=mutation):
                self.make_source()
                self.edit(mutation)
                self.assert_rejected_without_rows()

    def test_imported_finance_and_nested_evidence_obey_role_scope_on_direct_requests(self):
        self.run_import()
        for role in Role.values:
            user = get_user_model().objects.create_user(role)
            Profile.objects.create(user=user, role=role)
            self.client.force_login(user)
            allowed = role in ('ceo', 'finance', 'operations')
            response = self.client.get('/api/v1/events/EVT-015/finance/?role=ceo')
            rows = response.json()['data']
            self.assertEqual(len(rows), 4 if allowed else 0)
            direct = self.client.get('/finance/CLM-2026-H2-002/')
            self.assertEqual(direct.status_code, 200 if allowed else 404)
            if allowed:
                target = next(r for r in rows if r['id'] == 'CLM-2026-H2-002')
                self.assertEqual(target['source_details']['payment_status'], 'unpaid')
            else:
                self.assertNotContains(response, 'BUD-SYNTH-OPS')
                self.assertNotContains(response, 'SYNTH-RECEIPT')
                self.assertNotContains(direct, '12345', status_code=404)
            common = self.client.get('/api/v1/events/EVT-015/').json()['data']
            self.assertNotIn('source_details', common)
            self.assertNotIn('12345', str(common))
        pending = get_user_model().objects.create_user('pending')
        self.client.force_login(pending)
        self.assertEqual(self.client.get('/api/v1/events/EVT-015/finance/').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get('/api/v1/events/EVT-015/finance/').status_code, 401)

    def test_cross_table_id_collision_and_wrong_event_are_rejected(self):
        for mutation in (
            lambda w: setattr(w['정산요청']['B7'], 'value', 'EVT-UNVERIFIED'),
            lambda w: setattr(w['지급예정']['A7'], 'value', 'CLM-2026-H2-002'),
        ):
            self.make_source()
            self.edit(mutation)
            self.assert_rejected_without_rows()
        def collide_budget(w):
            w['예산']['A17'] = 'CLM-2026-H2-002'
            w['정산요청']['F7'] = 'CLM-2026-H2-002'
            w['정산요청']['F8'] = 'CLM-2026-H2-002'
            w['지급예정']['F7'] = 'CLM-2026-H2-002'
            w['거래내역']['G7'] = 'CLM-2026-H2-002'
            w['거래내역']['G8'] = 'CLM-2026-H2-002'
        self.make_source()
        self.edit(collide_budget)
        self.assert_rejected_without_rows()

    def normalize_ids_for_all(self):
        replacements = {'CLM-SYNTH-PAID': 'CLM-2026-H2-099', 'PAY-SYNTH': 'PAY-2026-H2-099',
            'TXN-SYNTH-PAID': 'TXN-2026-H2-098', 'TXN-SYNTH-PAY': 'TXN-2026-H2-099', 'TXN-SYNTH-INCOME': 'TXN-2026-H2-100'}
        def change(w):
            for sheet in w:
                for row in sheet:
                    for cell in row:
                        if isinstance(cell.value, str) and cell.value in replacements:
                            cell.value = replacements[cell.value]
        self.edit(change)

    def test_all_scope_extends_existing_snapshot_and_does_not_invent_event_for_edu_schedule(self):
        self.normalize_ids_for_all()
        def change(w):
            w['정산요청'].append(['CLM-2026-H2-997', 'EVT-030', '교육·지식관리부', 4, None, None, '요청'])
            w['정산요청'].append(['CLM-2026-H2-998', 'EDU-2026-H2-11', '교육·지식관리부', 5, None, None, '요청'])
        self.edit(change)
        self.run_import()
        original = FinanceRecord.objects.get(pk='CLM-2026-H2-002').source_details
        self.run_import(all_records=True)
        self.assertEqual(FinanceRecord.objects.count(), 6)
        self.assertEqual(set(Event.objects.values_list('id', flat=True)), {'EVT-015', 'EVT-030'})
        record = FinanceRecord.objects.get(pk='CLM-2026-H2-998')
        self.assertIsNone(record.event_id)
        self.assertEqual(record.source_details['schedule_id'], 'EDU-2026-H2-11')
        self.assertEqual(FinanceRecord.objects.get(pk='CLM-2026-H2-002').source_details, original)
        self.assertIn('신규 객체 0건', self.run_import(all_records=True))

    def test_all_scope_uses_each_original_period_basis_date(self):
        self.normalize_ids_for_all()
        def change(w):
            w['예산']['A9'] = '2026-H1'
            w['예산']['B9'] = date(2026, 6, 30)
            w['정산요청'].append(['CLM-2026-H1-001', 'EVT-002', '교육·지식관리부', None, None, None, '요청'])
        self.edit(change)
        self.run_import(all_records=True)
        self.assertEqual(FinanceRecord.objects.get(pk='CLM-2026-H1-001').as_of, date(2026, 6, 30))
        self.assertEqual(FinanceRecord.objects.get(pk='CLM-2026-H2-002').as_of, date(2026, 11, 26))
