from html.parser import HTMLParser

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import AccountingRow,FinanceRecord,Profile


class Forms(HTMLParser):
    def __init__(self):
        super().__init__();self.forms=[];self.current=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='form':self.current={'attrs':attrs,'inputs':{}};self.forms.append(self.current)
        if tag in ('input','select') and self.current is not None and 'name' in attrs:
            self.current['inputs'][attrs['name']]=attrs.get('value')
    def handle_endtag(self,tag):
        if tag=='form':self.current=None


class FinanceControlTests(TestCase):
    def setUp(self):
        user=get_user_model().objects.create_user('reader')
        Profile.objects.create(user=user,role='education');self.client.force_login(user)
        FinanceRecord.objects.create(id='F-SYNTH',source_type='claim',department='operations',amount_krw=0)
        AccountingRow.objects.create(sheet='claim',source_key='C-SYNTH',title='정산 예시',department='operations',
            category='교통',data={'요청액':0},workbook_sha256='a'*64)

    def test_finance_navigation_and_balance_expander_removed_but_urls_and_records_remain(self):
        for path in ('/finance/','/finance/F-SYNTH/','/finance/sheets/claim/','/finance/sheets/claim/C-SYNTH/'):
            page=self.client.get(path)
            self.assertEqual(page.status_code,200)
            self.assertNotContains(page,'aria-label="재무 시트"')
            self.assertNotContains(page,'반기별 계산 근거')
            self.assertNotContains(page,'href="/finance/sheets/budget/"')
        self.assertEqual(FinanceRecord.objects.count(),1)
        self.assertEqual(AccountingRow.objects.count(),1)

    def test_sort_is_separate_auto_submit_form_preserving_search_filters_but_not_page(self):
        for path in ('/finance/','/finance/sheets/claim/'):
            page=self.client.get(path,{'q':'<확인>','category':'교통','department':'operations','sort':'title','page':'2'})
            parser=Forms();parser.feed(page.content.decode())
            sort_form=next(form for form in parser.forms if 'data-auto-sort' in form['attrs'])
            self.assertEqual(sort_form['attrs']['class'], 'finance-sort')
            self.assertEqual(sort_form['attrs']['method'],'get')
            self.assertEqual(sort_form['inputs']['q'],'<확인>')
            self.assertEqual(sort_form['inputs']['category'],'교통')
            self.assertNotIn('page',sort_form['inputs'])
            self.assertEqual(sort_form['inputs']['sort'],None)  # visible select, not a search-form hidden field
            search=next(form for form in parser.forms if form is not sort_form and 'q' in form['inputs'])
            self.assertEqual(search['inputs']['sort'],'title')
            self.assertContains(page,'core/finance_sort.js')
            self.assertNotContains(page,'value="<확인>"')
