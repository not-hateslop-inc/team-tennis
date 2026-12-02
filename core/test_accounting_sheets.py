"""가상 XLSX/가상 행으로 검증. 제공 원본이나 사용자 비밀번호를 포함하지 않는다."""
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from . import test_accounting_import as fixtures
from .accounting_sheets import import_sheet_rows
from .models import AccountingRow, ActionItem, Event, FinanceRecord, Profile


class SheetImportTests(TestCase):
    edit = fixtures.AccountingImportTests.edit

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name)/'synthetic.xlsx'
        fixtures.AccountingImportTests.make_source(self)
        fixtures.AccountingImportTests.normalize_ids_for_all(self)
        def enrich(book):
            replacements={'BUD-SYNTH-OPS':'BUD-2026-H2-099'}
            for sheet in book:
                for row in sheet:
                    for cell in row:
                        if isinstance(cell.value,str) and cell.value in replacements:
                            cell.value=replacements[cell.value]
            extras={'예산':(16,{'지출 항목':'가상 예산','승인일':date(2026,7,1),'집행액':0,'잔여 예산':None}),
                    '거래내역':(6,{'거래 내역':'가상 거래','분류':'가상 분류'}),
                    '정산요청':(6,{'사용 목적':'가상 정산','지출 항목':'교통','사용일':date(2026,11,19)}),
                    '지급예정':(6,{'지급 목적':'가상 지급','지출 항목':'대여'})}
            for name,(header,columns) in extras.items():
                sheet=book[name]
                for label,value in columns.items():
                    index=sheet.max_column+1
                    sheet.cell(header,index,label)
                    for number in range(header+1,sheet.max_row+1):
                        sheet.cell(number,index,value)
            for index,label in enumerate(['기초 잔액','예상 수입','실제 수입','실제 지출','잔액','승인된 미지급액','지급 반영 잔액','검토 전 요청액'],3):
                book['예산'].cell(7,index,label)
                book['예산'].cell(8,index,0)
            policy=book.create_sheet('권한기준')
            labels=['규칙 ID','규칙 유형','적용 대상자','대상 데이터','부서 범위','허용 작업','적용 조건','처리 기준','우선순위','적용 시작일','적용 종료일','비고']
            for index,label in enumerate(labels,1): policy.cell(6,index,label)
            policy.append(['RULE-SYNTH','열람','가상 담당자','회계','전체','조회',None,'가상 정책',1,date(2026,1,1),None,None])
        self.edit(enrich)

    def test_import_rerun_preserves_original_null_zero_dates_and_existing_service_state(self):
        before=sha256(self.source.read_bytes()).hexdigest()
        event=Event.objects.create(id='EVT-SERVICE',title='별도 행사')
        user=get_user_model().objects.create_user('existing')
        action=ActionItem.objects.create(event=event,description='서비스 검토',review_status='confirmed',assignee=user)
        created,total=import_sheet_rows(self.source)
        self.assertEqual((created,total),(9,9))  # 예산1+요약1+거래3+정산2+지급1+규칙1
        self.assertEqual(import_sheet_rows(self.source),(0,9))
        self.assertEqual(sha256(self.source.read_bytes()).hexdigest(),before)
        self.assertEqual(FinanceRecord.objects.count(),0)  # 검증용 등록은 rollback
        self.assertEqual(Event.objects.count(),1)
        action.refresh_from_db()
        self.assertEqual((action.review_status,action.assignee_id),('confirmed',user.pk))
        budget=AccountingRow.objects.get(sheet='budget',section='detail')
        self.assertEqual(budget.data['집행액'],0)
        self.assertIsNone(budget.data['잔여 예산'])
        self.assertEqual(budget.as_of,date(2026,11,26))
        self.assertIsNone(AccountingRow.objects.get(sheet='policy').as_of)
        claim=AccountingRow.objects.get(source_key='CLM-2026-H2-002')
        self.assertEqual(claim.status,'승인')
        self.assertIsNone(claim.data['지급일'])
        self.assertEqual(claim.data['지급 예정일'],'2026-11-27')
        self.assertEqual(claim.payment_label,'승인 후 미지급')
        paid=AccountingRow.objects.get(source_key='CLM-2026-H2-099')
        self.assertEqual(paid.status,'지급 완료')
        self.assertEqual(paid.data['연결 거래 ID'],'TXN-2026-H2-098')
        self.assertEqual(paid.payment_label,'지급 완료')

    def test_dry_run_and_snapshot_collision_are_atomic(self):
        self.assertEqual(import_sheet_rows(self.source,dry_run=True),(9,9))
        self.assertFalse(AccountingRow.objects.exists())
        AccountingRow.objects.create(sheet='policy',source_key='RULE-SYNTH',title='충돌',data={'x':1},workbook_sha256='x'*64)
        with self.assertRaises(CommandError): import_sheet_rows(self.source)
        self.assertEqual(AccountingRow.objects.count(),1)

    def test_seed_conflict_missing_sheet_missing_header_and_duplicate_ids_stop_without_writes(self):
        call_command('seed_demo',stdout=StringIO())
        with self.assertRaises(CommandError): import_sheet_rows(self.source)
        self.assertFalse(AccountingRow.objects.exists())
        FinanceRecord.objects.all().delete()
        ActionItem.objects.all().delete()
        Event.objects.all().delete()
        original=self.source.read_bytes()
        for mutate in (lambda w:w.remove(w['권한기준']),
                       lambda w:setattr(w['권한기준']['F6'],'value','누락'),
                       lambda w:w['권한기준'].append([c.value for c in w['권한기준'][7]]),
                       lambda w:w['권한기준'].delete_rows(7),
                       lambda w:setattr(w['거래내역']['E7'],'value',date(2026,11,27))):
            with self.subTest(mutate=mutate):
                self.source.write_bytes(original)
                self.edit(mutate)
                with self.assertRaises(CommandError): import_sheet_rows(self.source)
                self.assertFalse(AccountingRow.objects.exists())
                self.assertFalse(FinanceRecord.objects.exists())

    def test_changed_file_does_not_replace_existing_snapshot(self):
        import_sheet_rows(self.source)
        def change(w): w['권한기준']['H7']='변경된 규칙'
        self.edit(change)
        with self.assertRaises(CommandError): import_sheet_rows(self.source)
        self.assertEqual(AccountingRow.objects.get(sheet='policy').title,'가상 정책')

    def test_formula_cache_missing_remains_null_and_formula_is_retained(self):
        def change(w):
            labels=[c.value for c in w['예산'][16]]
            w['예산'].cell(17,labels.index('잔여 예산')+1,'=1+1')
        self.edit(change)
        import_sheet_rows(self.source)
        row=AccountingRow.objects.get(sheet='budget',section='detail')
        self.assertIsNone(row.data['잔여 예산'])
        self.assertEqual(row.formulas['잔여 예산'],'=1+1')

    def test_original_past_period_basis_is_kept_and_future_basis_is_rejected(self):
        def past(w):
            w['예산']['A9']='2025-H2'
            w['예산']['B9']=date(2025,12,31)
            w['정산요청'].append(['CLM-2025-H2-001','EVT-001','교육·지식관리부',0,None,None,'요청',None,None,None,None,'과거 가상 요청','교육',date(2025,12,20)])
        self.edit(past)
        import_sheet_rows(self.source)
        row=AccountingRow.objects.get(source_key='CLM-2025-H2-001')
        self.assertEqual(row.as_of,date(2025,12,31))
        self.assertEqual(row.amount_krw,0)
        def future(w): w['예산']['B9']=date(2027,1,1)
        self.edit(future)
        with self.assertRaises(CommandError): import_sheet_rows(self.source)
        row.refresh_from_db()
        self.assertEqual(row.as_of,date(2025,12,31))


class SheetPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users={}
        for role in ('ceo','finance','education','operations'):
            user=get_user_model().objects.create_user(role)
            Profile.objects.create(user=user,role=role)
            cls.users[role]=user
        for kind in AccountingRow.Sheet.values:
            for dept in ('education','operations','finance'):
                AccountingRow.objects.create(sheet=kind,source_key=f'{kind}-{dept}',original_id=f'{kind}-{dept}',
                    title=f'TITLE-{dept}',department=dept,category=f'CATEGORY-{dept}',status=f'STATUS-{dept}',
                    amount_krw=0 if dept=='education' else None,record_date=date(2026,11,20),as_of=date(2026,11,26),
                    data={'사용 목적':f'PRIVATE-{dept}','금액':0 if dept=='education' else None},workbook_sha256='a'*64)
        AccountingRow.objects.create(sheet='budget',section='summary',source_key='2026-H2',title='COMPANY-TOTAL',data={'잔액':9999},workbook_sha256='a'*64)

    def test_every_sheet_list_detail_filters_sorts_counts_respect_role(self):
        for role,user in self.users.items():
            self.client.force_login(user)
            manager=role in ('ceo','finance')
            for sheet in AccountingRow.Sheet.values:
                url=f'/finance/sheets/{sheet}/'
                response=self.client.get(url,{'sort':'title','role':'ceo'})
                if sheet=='policy' and not manager:
                    self.assertEqual(response.status_code,403)
                    self.assertContains(response,'CEO·재무',status_code=403)
                    self.assertNotContains(response,'CEO·운영',status_code=403)
                else:
                    self.assertEqual(response.status_code,200)
                    self.assertEqual(response.context['page_obj'].paginator.count,3 if manager else 1)
                    if not manager:
                        for other in {'education','operations','finance'}-{role}:
                            for prefix in ('TITLE','CATEGORY','STATUS','PRIVATE'):
                                self.assertNotContains(response,f'{prefix}-{other}')
                            filtered=self.client.get(url,{'q':f'TITLE-{other}','category':f'CATEGORY-{other}','sort':'amount_desc'})
                            self.assertEqual(filtered.context['page_obj'].paginator.count,0)
                            self.assertNotContains(filtered,f'CATEGORY-{other}')
                for dept in ('education','operations','finance'):
                    detail=self.client.get(url+f'{sheet}-{dept}/')
                    allowed=manager or (sheet!='policy' and dept==role)
                    self.assertEqual(detail.status_code,200 if allowed else 404)
                    if allowed and dept=='education': self.assertContains(detail,'0 원')
                    if not allowed: self.assertNotContains(detail,f'PRIVATE-{dept}',status_code=404)
            summary=self.client.get('/finance/sheets/budget/?section=summary')
            self.assertEqual(summary.status_code,200 if manager else 403)
            self.assertEqual(self.client.get('/finance/sheets/budget/2026-H2/').status_code,200 if manager else 404)

    def test_links_cannot_fetch_cross_department_evidence_and_output_is_escaped(self):
        row=AccountingRow.objects.get(sheet='claim',department='education')
        row.title='<script>alert(1)</script>'
        row.data={'예산 ID':'budget-finance','연결 거래 ID':'transaction-finance','금액':None}
        row.save()
        self.client.force_login(self.users['education'])
        response=self.client.get('/finance/sheets/claim/claim-education/')
        self.assertEqual(response.context['links'],[])
        self.assertNotContains(response,'PRIVATE-finance')
        self.assertNotContains(response,'<script>')
        self.assertContains(response,'미기록')
        self.client.force_login(self.users['ceo'])
        response=self.client.get('/finance/sheets/claim/claim-education/')
        self.assertEqual(len(response.context['links']),2)

    def test_anonymous_pending_read_only_and_invalid_inputs(self):
        self.assertEqual(self.client.get('/finance/sheets/transaction/').status_code,302)
        pending=get_user_model().objects.create_user('pending')
        self.client.force_login(pending)
        self.assertEqual(self.client.get('/finance/sheets/transaction/').status_code,403)
        self.client.force_login(self.users['finance'])
        self.assertEqual(self.client.post('/finance/sheets/payment/').status_code,405)
        self.assertEqual(self.client.post('/finance/sheets/payment/payment-finance/').status_code,405)
        self.assertEqual(self.client.get('/finance/sheets/unknown/').status_code,404)
        self.assertEqual(self.client.get('/finance/sheets/payment/?section=summary').status_code,404)
        response=self.client.get('/finance/sheets/payment/',{'sort':'data; DROP TABLE core_profile;'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context['sort'],'date_desc')

    def test_filter_sort_and_pagination_keep_the_selected_scope(self):
        for index in range(27):
            AccountingRow.objects.create(sheet='claim',source_key=f'EXTRA-{index:02}',title=f'항목 {index:02}',
                department='education',category='추가',status='요청',record_date=date(2025,1,1),amount_krw=index,
                data={'요청액':index},workbook_sha256='a'*64)
        self.client.force_login(self.users['education'])
        url='/finance/sheets/claim/'
        response=self.client.get(url,{'category':'추가','status':'요청','sort':'amount_desc'})
        self.assertEqual(response.context['page_obj'].paginator.count,27)
        self.assertEqual(response.context['page_obj'][0].amount_krw,26)
        self.assertContains(response,'sort=amount_desc')
        self.assertContains(response,'page=2')
        next_page=self.client.get(url,{'category':'추가','status':'요청','sort':'amount_desc','page':2})
        self.assertEqual([r.amount_krw for r in next_page.context['page_obj']],[1,0])
        self.assertEqual(self.client.get(url,{'sort':'date_asc'}).context['page_obj'][0].record_date,date(2025,1,1))
        self.assertEqual(self.client.get(url,{'sort':'date_desc'}).context['page_obj'][0].record_date,date(2026,11,20))
