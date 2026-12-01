import json
import secrets
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import CommonPasswordValidator
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from .models import ActionItem, Document, Event, FinanceRecord, Profile, RecruitmentRecord, Role


class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {}
        for role in Role.values:
            user = get_user_model().objects.create_user(role)
            Profile.objects.create(user=user, role=role)
            cls.users[role] = user
        cls.event = Event.objects.create(id='EVT-020', title='전체 목록 행사')
        Event.objects.create(id='EVT-015', title='대표 예시')
        cls.doc = Document.objects.create(id='DOC-PUBLIC', title='확보된 교육 자료', department='education', body='<script>alert(1)</script> 원본 텍스트')
        Document.objects.create(id='DOC-MISSING', title='본문 없는 문서', department='operations')
        Document.objects.create(id='DOC-FINANCE', title='PRIVATE-DOCUMENT-TITLE', department='finance', body='PRIVATE-DOCUMENT-BODY', source_reference='PRIVATE-DOCUMENT-SOURCE')
        for department, amount in [('education', None), ('finance', 0), ('operations', 1234)]:
            FinanceRecord.objects.create(id='FIN-' + department, event=cls.event, department=department, amount_krw=amount,
                source_type='claim', status='승인', as_of=date(2026, 11, 26), source_reference='PRIVATE-SOURCE-' + department,
                source_details={'payment_status': 'unpaid', 'approved_amount_krw': amount, 'scheduled_payment_date': '2026-11-27'})
        RecruitmentRecord.objects.create(id='REC-BOARD', title='PRIVATE-RECRUITMENT-TITLE', detail=json.dumps({'지원자 ID': 'REC-BOARD', '면접일': None, '평가 메모': 'PRIVATE-RECRUITMENT-BODY'}))

    def test_lists_and_details_preserve_role_scope(self):
        for role,user in self.users.items():
            self.client.force_login(user)
            finance = self.client.get('/finance/')
            self.assertEqual(finance.status_code, 200)
            self.assertEqual(finance.context['page_obj'].paginator.count, 3 if role in ('ceo','finance') else 1)
            docs = self.client.get('/documents/')
            financial_docs_allowed = role in ('ceo','finance')
            self.assertEqual(docs.context['page_obj'].paginator.count, 3 if financial_docs_allowed else 2)
            self.assertEqual(self.client.get('/documents/DOC-FINANCE/').status_code, 200 if financial_docs_allowed else 404)
            for department in ('education','finance','operations'):
                allowed = role in ('ceo','finance') or department == role
                detail = self.client.get('/finance/FIN-' + department + '/')
                self.assertEqual(detail.status_code, 200 if allowed else 404)
                if not allowed:
                    self.assertNotContains(finance, 'PRIVATE-SOURCE-' + department)
                    self.assertNotContains(detail, 'PRIVATE-SOURCE-' + department, status_code=404)
            recruitment_allowed = role in ('ceo','operations')
            listing = self.client.get('/recruitment/')
            self.assertEqual(listing.status_code, 200 if recruitment_allowed else 403)
            detail = self.client.get('/recruitment/REC-BOARD/')
            self.assertEqual(detail.status_code, 200 if recruitment_allowed else 404)
            if not recruitment_allowed:
                self.assertNotIn('PRIVATE-RECRUITMENT', listing.content.decode())
                self.assertNotIn('PRIVATE-RECRUITMENT', detail.content.decode())

    def test_all_available_events_are_listed_and_links_work(self):
        self.client.force_login(self.users['education'])
        response = self.client.get('/')
        self.assertContains(response, '/events/EVT-020/')
        self.assertContains(response, '/events/EVT-015/')
        for path in ('/events/EVT-020/', '/documents/DOC-PUBLIC/', '/documents/DOC-MISSING/'):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertContains(self.client.get('/documents/DOC-MISSING/'), '본문을 확보하지 못했습니다')

    def test_search_applies_permissions_before_matching(self):
        self.client.force_login(self.users['operations'])
        self.assertEqual(self.client.get('/finance/?q=education').context['page_obj'].paginator.count, 0)
        response = self.client.get('/documents/?q=PRIVATE')
        self.assertEqual(response.context['page_obj'].paginator.count, 0)
        self.assertNotContains(response, 'PRIVATE-DOCUMENT-SOURCE')
        self.assertNotContains(response, 'PRIVATE-DOCUMENT-BODY')
        self.assertContains(self.client.get('/?q=전체 목록'), '/events/EVT-020/')
        self.assertEqual(self.client.get('/?q=missing').context['page_obj'].paginator.count, 0)

    def test_list_pagination_and_invalid_page(self):
        self.client.force_login(self.users['ceo'])
        Event.objects.bulk_create([Event(id=f'EVT-X{i:03}', title=f'행사 {i}') for i in range(30)])
        response = self.client.get('/')
        self.assertEqual(len(response.context['page_obj']), 25)
        self.assertEqual(response.context['page_obj'].paginator.count, 32)
        self.assertContains(response, 'page=2')
        self.assertEqual(self.client.get('/?page=2').status_code, 200)
        self.assertEqual(self.client.get('/?page=invalid').status_code, 200)

    def test_source_and_query_text_are_escaped(self):
        self.client.force_login(self.users['operations'])
        response = self.client.get('/documents/DOC-PUBLIC/')
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>')
        self.assertNotContains(self.client.get('/documents/?q=<script>alert(1)</script>'), '<script>')

    def test_payment_missing_zero_and_basis_date_are_distinct(self):
        self.client.force_login(self.users['ceo'])
        self.assertContains(self.client.get('/finance/FIN-finance/'), '0 원')
        page = self.client.get('/finance/FIN-education/')
        self.assertContains(page, '미기록')
        self.assertContains(page, '승인 후 미지급')
        self.assertContains(page, '2026-11-26')
        self.assertContains(page, '2026-11-27')
        self.assertContains(page, '기준일 이후 실제 지급 여부는 단정하지 않습니다')

    def test_recruitment_missing_values_and_text_are_preserved(self):
        self.client.force_login(self.users['operations'])
        response = self.client.get('/recruitment/REC-BOARD/')
        self.assertContains(response, '면접일')
        self.assertContains(response, '미기록')
        self.assertContains(response, 'PRIVATE-RECRUITMENT-BODY')

    def test_lists_require_approval_and_authentication(self):
        paths = ('/documents/', '/documents/DOC-PUBLIC/', '/finance/', '/recruitment/')
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 302)
        pending = get_user_model().objects.create_user('pending')
        Profile.objects.create(user=pending, requested_department='finance')
        self.client.force_login(pending)
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 403)


@override_settings(DEBUG=True)
class PrepareMVPUsersTests(TestCase):
    def setUp(self):
        self.other = get_user_model().objects.create_user('unrelated')
        Profile.objects.create(user=self.other, role='education')
        self.park = get_user_model().objects.create_user('park')
        Profile.objects.create(user=self.park, role='education')
        event = Event.objects.create(id='EVT-KEEP', title='보존 행사')
        self.action = ActionItem.objects.create(event=event, assignee=self.park, assigned_role='education', description='보존 검토', review_status='confirmed')
        self.password = secrets.token_hex(2)

    def prepare(self, weak=False):
        with patch('core.management.commands.prepare_mvp_users.getpass', return_value=self.password):
            call_command('prepare_mvp_users', allow_weak_password=weak, stdout=StringIO())

    def test_only_four_accounts_are_reset_and_related_data_is_preserved(self):
        self.prepare(weak=True)
        self.prepare(weak=True)
        self.assertEqual(get_user_model().objects.count(), 5)
        for username,role in [('noh','ceo'),('kim','education'),('lee','finance'),('park','operations')]:
            user = get_user_model().objects.get(username=username)
            self.assertTrue(user.check_password(self.password))
            self.assertEqual(user.profile.role, role)
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
        self.assertEqual(get_user_model().objects.get(username='park').pk, self.park.pk)
        self.assertEqual(Profile.objects.get(user=self.other).role, 'education')
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, 'confirmed')
        self.assertEqual(self.action.assignee_id, self.park.pk)
        self.assertEqual(self.action.assigned_role, 'education')

    def test_weak_password_needs_explicit_override_and_signup_policy_stays_strong(self):
        with self.assertRaises(CommandError):
            self.prepare()
        self.assertEqual(get_user_model().objects.count(), 2)
        self.prepare(weak=True)
        response = self.client.post('/accounts/signup/', {'username': 'normal-signup', 'first_name': '가입', 'department': 'finance', 'password1': self.password, 'password2': self.password})
        self.assertEqual(response.status_code, 200)
        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(get_user_model().objects.filter(username='normal-signup').exists())

    @override_settings(DEBUG=False)
    def test_disabled_outside_local_debug(self):
        with self.assertRaises(CommandError):
            self.prepare(weak=True)
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_mismatch_rolls_back(self):
        with patch('core.management.commands.prepare_mvp_users.getpass', side_effect=[self.password, self.password + 'x']):
            with self.assertRaises(CommandError):
                call_command('prepare_mvp_users', allow_weak_password=True, stdout=StringIO())
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_case_conflict_does_not_reset_unrelated_identity(self):
        get_user_model().objects.create_user('NOH')
        with self.assertRaises(CommandError):
            self.prepare(weak=True)
        self.assertFalse(get_user_model().objects.filter(username='noh').exists())

    def test_common_password_policy_is_unchanged_by_local_override(self):
        self.password = next(value for value in CommonPasswordValidator().passwords if len(value) == 8 and value.isascii() and value.isalpha())
        self.prepare(weak=True)
        response = self.client.post('/accounts/signup/', {'username': 'normal-signup', 'first_name': '가입', 'department': 'education', 'password1': self.password, 'password2': self.password})
        self.assertEqual(response.status_code, 200)
        errors = response.context['form'].errors.as_data()['password2']
        self.assertIn('password_too_common', [error.code for error in errors])
        self.assertFalse(get_user_model().objects.filter(username='normal-signup').exists())
