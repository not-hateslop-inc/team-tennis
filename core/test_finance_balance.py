from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from .finance_balance import balance_summaries
from .models import AccountingRow, Event, FinanceRecord, Profile


BASIS=date(2026,11,26)


class BalanceTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user('reader')
        Profile.objects.create(user=self.user,role='education')
        self.client.force_login(self.user)
        self.summary=AccountingRow.objects.create(sheet='budget',section='summary',source_key='2026-H2',
            title='2026-H2',as_of=BASIS,workbook_sha256='a'*64,data={
                '기초 잔액':100,'실제 수입':50,'실제 지출':40,'잔액':110,
                '승인된 미지급액':20,'지급 반영 잔액':90,'검토 전 요청액':5})
        self.income=self.row('transaction','IN',50,{'반기':'2026-H2','입출금 구분':'입금'})
        self.paid=self.row('transaction','OUT',40,{'반기':'2026-H2','입출금 구분':'출금','원천 유형':'정산','원천 ID':'PAID'})
        self.row('claim','PAID',40,{'승인액':40,'연결 거래 ID':'OUT','지급일':'2026-11-25'},'지급 완료')
        self.row('payment','UNPAID',20,{'승인액':20,'연결 거래 ID':None,'지급일':None},'승인')
        self.row('claim','REQUEST',5,{'연결 거래 ID':None,'지급일':None},'요청')

    def row(self,sheet,key,amount,data,status=None):
        return AccountingRow.objects.create(sheet=sheet,source_key=key,department='operations',
            amount_krw=amount,data=data,status=status,record_date=date(2026,11,25),as_of=BASIS,workbook_sha256='a'*64)

    def test_balance_reconciles_cash_once_and_keeps_unpaid_requests_separate(self):
        result=balance_summaries(self.user)[0]
        self.assertTrue(result['verified'],result['reason'])
        self.assertEqual((result['balance'],result['after_unpaid'],result['unreviewed']),(110,90,5))
        self.assertEqual((result['transaction_count'],result['paid_count']),(2,1))
        response=self.client.get('/finance/')
        self.assertContains(response,'2026-11-26')
        self.assertContains(response,'110 원')
        self.assertContains(response,'90 원')

    def test_missing_and_zero_are_different_and_mismatch_is_not_presented_as_verified_balance(self):
        self.summary.data['잔액']=None
        self.summary.save()
        self.assertFalse(balance_summaries(self.user)[0]['verified'])
        self.assertContains(self.client.get('/finance/'),'확인 필요')
        self.summary.data.update({'기초 잔액':0,'잔액':10,'지급 반영 잔액':-10})
        self.summary.save()
        self.assertTrue(balance_summaries(self.user)[0]['verified'])

    def test_missing_transaction_wrong_direction_future_date_duplicate_payment_and_changed_source_fail(self):
        original=dict(self.paid.data)
        for field,value in [('data',dict(original,**{'입출금 구분':'입금'})),
                            ('record_date',date(2026,11,27)),('amount_krw',None),('workbook_sha256','b'*64)]:
            with self.subTest(field=field):
                old=getattr(self.paid,field)
                setattr(self.paid,field,value)
                self.paid.save()
                self.assertFalse(balance_summaries(self.user)[0]['verified'])
                setattr(self.paid,field,old)
                self.paid.save()
        self.row('claim','DUPLICATE',40,{'승인액':40,'연결 거래 ID':'OUT','지급일':'2026-11-25'},'지급 완료')
        self.assertFalse(balance_summaries(self.user)[0]['verified'])
        AccountingRow.objects.get(source_key='DUPLICATE').delete()
        self.paid.delete()
        self.assertFalse(balance_summaries(self.user)[0]['verified'])

    def test_pending_and_anonymous_cannot_read_balance(self):
        pending=get_user_model().objects.create_user('pending')
        self.assertEqual(balance_summaries(pending),[])
        self.client.force_login(pending)
        self.assertEqual(self.client.get('/finance/').status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get('/finance/').status_code,302)


class FinanceDateTests(TestCase):
    def setUp(self):
        user=get_user_model().objects.create_user('approved')
        Profile.objects.create(user=user,role='operations')
        self.client.force_login(user)

    def test_finance_and_source_payment_dates_do_not_use_scheduled_date_and_missing_sorts_last(self):
        event=Event.objects.create(id='EVT-DATE',title='날짜 검증')
        for key,kind,occurred,paid in [('C-OLDER','claim',date(2026,10,1),None),
                                      ('C-NEWER','claim',date(2026,11,20),None),
                                      ('P-PAID','payment',date(2030,1,1),'2026-11-21'),
                                      ('P-MISSING','payment',date(2040,1,1),None)]:
            AccountingRow.objects.create(sheet=kind,source_key=key,title=key,record_date=occurred,
                department='finance',data={'지급일':paid},workbook_sha256='a'*64)
            FinanceRecord.objects.create(id=key,event=event,source_type=kind,department='finance',source_details={'payment_date':paid})
        response=self.client.get('/finance/')
        self.assertEqual([r.pk for r in response.context['page_obj']],['P-PAID','C-NEWER','C-OLDER','P-MISSING'])
        self.assertEqual([r['id'] for r in self.client.get('/api/v1/events/EVT-DATE/finance/').json()['data']],['P-PAID','C-NEWER','C-OLDER','P-MISSING'])
        self.assertEqual([r.pk for r in self.client.get('/finance/?sort=date_asc').context['page_obj']],['C-OLDER','C-NEWER','P-PAID','P-MISSING'])
        sheet=self.client.get('/finance/sheets/payment/')
        self.assertEqual([r.source_key for r in sheet.context['page_obj']],['P-PAID','P-MISSING'])
        self.assertContains(sheet,'실제 지급일')
        self.assertNotContains(sheet,'2040-01-01')
        self.assertContains(sheet,'미기록')
