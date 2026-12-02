from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from .models import FinanceRecord, RecruitingRecord, ReviewEvent
from .roles import Role


class ProtectedRecordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {}
        for role in Role:
            user = get_user_model().objects.create_user(username=role.value)
            user.groups.add(Group.objects.get_or_create(name=role.value)[0])
            cls.users[role] = user
        cls.unassigned = get_user_model().objects.create_user(username='unassigned')
        cls.event = ReviewEvent.objects.create(id='EVT-015', title='행사 시연')
        cls.other_event = ReviewEvent.objects.create(id='EVT-210', title='다른 행사')
        cls.operations = FinanceRecord.objects.create(
            id='CLM-TEST-OPS', event=cls.event, department='operations',
            amount_krw=48000, status='승인·미지급', as_of=date(2026, 11, 26),
            budget_id='BUD-TEST-OPS', source_type='claim', source_reference='운영부 원본 출처',
        )
        cls.education = FinanceRecord.objects.create(
            id='CLM-TEST-EDU', event=cls.event, department='education',
            amount_krw=None, source_reference='교육부 제한 출처',
        )
        cls.finance = FinanceRecord.objects.create(
            id='CLM-TEST-FIN', event=cls.event, department='finance',
            amount_krw=0, source_reference='재무부 제한 출처',
        )
        cls.other_finance = FinanceRecord.objects.create(
            id='CLM-TEST-OTHER', event=cls.other_event, department='operations',
        )
        cls.hiring = RecruitingRecord.objects.create(
            id='APP-TEST-001', event_id='EVT-013', field='테스트 분야',
            source_reference='채용 기록 전용 출처',
        )

    def test_anonymous_routes_redirect_and_finance_api_returns_json(self):
        urls = (
            reverse('finance-list'),
            reverse('finance-detail', args=[self.operations.pk]),
            reverse('hiring-list'),
            reverse('hiring-detail', args=[self.hiring.pk]),
        )
        for url in urls:
            self.assertRedirects(
                self.client.get(url), f'{reverse("login")}?next={url}', fetch_redirect_response=False,
            )
        response = self.client.get(reverse('finance-api', args=[self.event.pk]))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'unauthenticated')

    def test_finance_list_and_direct_detail_follow_role_scope(self):
        scopes = {
            Role.CEO: {self.operations.pk, self.education.pk, self.finance.pk, self.other_finance.pk},
            Role.FINANCE: {self.operations.pk, self.education.pk, self.finance.pk, self.other_finance.pk},
            Role.EDUCATION: {self.education.pk},
            Role.OPERATIONS: {self.operations.pk, self.other_finance.pk},
        }
        for role, enabled_ids in scopes.items():
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                page = self.client.get(reverse('finance-list'), {'role': 'ceo'})
                self.assertEqual(page.status_code, 200)
                self.assertIn('no-store', page.headers['Cache-Control'])
                for record in (self.operations, self.education, self.finance, self.other_finance):
                    response = self.client.get(
                        reverse('finance-detail', args=[record.pk]), {'role': 'ceo'},
                    )
                    if record.pk in enabled_ids:
                        self.assertContains(page, record.pk)
                        self.assertContains(response, record.pk)
                    else:
                        self.assertNotContains(page, record.pk)
                        self.assertEqual(response.status_code, 404)
                        self.assertNotContains(response, record.source_reference, status_code=404)

    def test_finance_api_returns_contract_fields_in_scope(self):
        url = reverse('finance-api', args=[self.event.pk])
        self.client.force_login(self.users[Role.OPERATIONS])
        response = self.client.get(url, {'role': 'ceo', 'department': 'education'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertJSONEqual(response.content, {'data': [{
            'id': self.operations.pk,
            'event_id': self.event.pk,
            'department': 'operations',
            'amount_krw': 48000,
            'status': '승인·미지급',
            'as_of': '2026-11-26',
            'budget_id': 'BUD-TEST-OPS',
            'source_type': 'claim',
            'source_reference': '운영부 원본 출처',
        }]})

        self.client.force_login(self.users[Role.FINANCE])
        response = self.client.get(url)
        rows = {row['id']: row for row in response.json()['data']}
        self.assertEqual(set(rows), {self.operations.pk, self.education.pk, self.finance.pk})
        self.assertIsNone(rows[self.education.pk]['amount_krw'])
        self.assertEqual(rows[self.finance.pk]['amount_krw'], 0)

    def test_finance_api_error_modes(self):
        api_url = reverse('finance-api', args=[self.event.pk])
        self.client.force_login(self.unassigned)
        response = self.client.get(api_url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error']['code'], 'forbidden')
        self.client.force_login(self.users[Role.CEO])
        response = self.client.get(reverse('finance-api', args=['EVT-000']))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['error']['code'], 'not_found')
        response = self.client.post(api_url)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.headers['Allow'], 'GET, HEAD')
        self.assertEqual(response.json()['error']['code'], 'method_not_allowed')

    def test_hiring_list_and_detail_admit_only_ceo_and_operations(self):
        for role in Role:
            with self.subTest(role=role):
                self.client.force_login(self.users[role])
                listing = self.client.get(reverse('hiring-list'))
                detail = self.client.get(reverse('hiring-detail', args=[self.hiring.pk]))
                if role in {Role.CEO, Role.OPERATIONS}:
                    self.assertContains(listing, self.hiring.pk)
                    self.assertContains(detail, self.hiring.source_reference)
                    self.assertIn('no-store', detail.headers['Cache-Control'])
                else:
                    self.assertNotContains(listing, self.hiring.pk, status_code=403)
                    self.assertNotContains(detail, self.hiring.source_reference, status_code=404)

    def test_finance_api_csrf_failure_uses_json(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users[Role.CEO])
        response = client.post(reverse('finance-api', args=[self.event.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error']['code'], 'forbidden')
