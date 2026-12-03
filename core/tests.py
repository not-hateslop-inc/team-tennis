import json
import secrets
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase

from .models import ActionItem, Document, Event, FinanceRecord, Profile, RecruitmentRecord, Role
from .permissions import finance_for


class FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.users = {}
        for role in Role.values:
            user = get_user_model().objects.create_user(role, password=cls.password)
            Profile.objects.create(user=user, role=role)
            cls.users[role] = user
        cls.pending = get_user_model().objects.create_user('pending', password=cls.password, is_staff=True, is_superuser=True)
        cls.event = Event.objects.create(id='EVT-TEST', title='공통 행사', status='행사 완료', as_of=date(2026, 11, 26))
        cls.doc = Document.objects.create(id='DOC-TEST', title='원본 문서', department='operations', status='초안')
        cls.doc.events.add(cls.event)
        for department, amount, status in [('operations', 48000, '승인·미지급'), ('education', None, None), ('finance', 0, '지급 완료')]:
            FinanceRecord.objects.create(id='F-' + department, event=cls.event, department=department,
                amount_krw=amount, status=status, as_of=date(2026, 11, 26), source_type='test', source_reference='가상 테스트')
        cls.action = ActionItem.objects.create(event=cls.event, description='공통 확인',
            assignee=cls.users['operations'], assigned_role='operations', source_document=cls.doc)
        cls.recruitment = RecruitmentRecord.objects.create(id='R-TEST', title='비공개 채용', detail='제한된 상세')

    def login_as(self, role):
        self.client.force_login(self.users[role])

    def change(self, payload, client=None):
        return (client or self.client).patch(f'/api/v1/actions/{self.action.pk}/',
            data=json.dumps(payload), content_type='application/json')

    def test_session_login_and_post_logout(self):
        landing = self.client.get('/')
        self.assertContains(landing, '<h1 id="landing-title">nothateslop inc.</h1>', html=True)
        self.assertContains(landing, 'Prompt The Future')
        self.assertContains(landing, 'Be The Pioneer')
        response = self.client.post('/accounts/login/', {'username': 'operations', 'password': self.password})
        self.assertRedirects(response, '/')
        self.assertEqual(self.client.get('/api/v1/me/').json()['data']['role'], 'operations')
        self.assertContains(self.client.get('/'), self.event.title)
        self.assertEqual(self.client.get('/accounts/logout/').status_code, 405)
        self.client.post('/accounts/logout/')
        self.assertEqual(self.client.get('/api/v1/me/').status_code, 401)

    def test_wrong_password_and_external_next(self):
        self.client.post('/accounts/login/', {'username': 'operations', 'password': secrets.token_urlsafe(20)})
        self.assertEqual(self.client.get('/api/v1/me/').status_code, 401)
        response = self.client.post('/accounts/login/?next=https://example.org/', {'username': 'operations', 'password': self.password})
        self.assertEqual(response.url, '/')

    def test_anonymous_api_json(self):
        for path in ['/api/v1/me/', '/api/v1/events/', '/api/v1/events/EVT-TEST/', '/api/v1/events/EVT-TEST/finance/', '/api/v1/events/EVT-TEST/actions/']:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertIn('error', response.json())

    def test_unapproved_role_denied_even_superuser(self):
        self.client.force_login(self.pending)
        for path in ['/', '/api/v1/events/', '/api/v1/events/EVT-TEST/finance/', '/finance/F-operations/', '/recruitment/R-TEST/']:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.change({'review_status': 'confirmed'}).status_code, 403)
        self.assertFalse(finance_for(self.pending).exists())

    def test_all_approved_roles_read_all_departments_in_api_and_html(self):
        for role in Role.values:
            self.login_as(role)
            data=self.client.get('/api/v1/events/EVT-TEST/finance/').json()['data']
            self.assertEqual({r['department'] for r in data},{'education','finance','operations'})
            page=self.client.get('/events/EVT-TEST/')
            for dept in ('education','finance','operations'):
                self.assertEqual(self.client.get('/finance/F-'+dept+'/').status_code,200)
                self.assertContains(page,'F-'+dept)

    def test_role_query_parameter_cannot_escalate(self):
        self.login_as('education')
        data = self.client.get('/api/v1/events/EVT-TEST/finance/?role=ceo&department=operations').json()['data']
        self.assertEqual({row['id'] for row in data}, {'F-education','F-finance','F-operations'})

    def test_recruitment_all_approved_roles_and_missing(self):
        for role in Role.values:
            self.login_as(role)
            self.assertContains(self.client.get('/recruitment/R-TEST/'),'제한된 상세')
            self.assertEqual(self.client.get('/recruitment/missing/').status_code,404)

    def test_event_pages_show_titles_and_ids_without_event_date_or_status(self):
        self.login_as('operations')
        self.event.event_date = date(2026, 11, 17)
        self.event.save(update_fields=['event_date'])
        Event.objects.create(id='EVT-ID-ONLY', title='EVT-ID-ONLY')
        linked = Event.objects.create(id='EVT-LINKED', title='EVT-LINKED')
        self.doc.events.add(linked)
        FinanceRecord.objects.filter(pk='F-education').update(event=linked)

        listing = self.client.get('/')
        self.assertContains(listing, 'data-workspace-role="operations"')
        self.assertContains(listing, '<span class="event-id">EVT-TEST</span>', html=True)
        self.assertContains(listing, '공통 행사')
        self.assertContains(listing, '연결 자료 없음')
        self.assertContains(listing, '교육 재무 기록 / 운영 문서')
        detail = self.client.get('/events/EVT-TEST/')
        self.assertContains(detail, '<p class="event-id">EVT-TEST</p>', html=True)
        self.assertContains(detail, '<h1 id="event-title">공통 행사</h1>', html=True)
        for response in (listing, detail):
            for hidden in ('행사일', '2026-11-17', '원본 상태', '행사 완료'):
                self.assertNotContains(response, hidden)

    def test_recruitment_result_sort_survives_search_and_pagination(self):
        self.login_as('ceo')
        results = [('A', None), ('B', ' 지원 철회 '), ('C', '불합격'), ('D', '합격')]
        RecruitmentRecord.objects.bulk_create([
            RecruitmentRecord(id=f'R-{identifier}-{index:02}', title='정렬 검증',
                status=status, as_of=date(2026, 11, 26))
            for identifier, status in results for index in range(25)
        ])
        for index, identifier in enumerate(('D', 'C', 'B', 'A'), start=1):
            response = self.client.get('/recruitment/', {'q': '검증', 'sort': 'result', 'page': index})
            self.assertEqual([row.id for row in response.context['page_obj']],
                             [f'R-{identifier}-{number:02}' for number in range(25)])
            self.assertContains(response, 'sort=result&amp;page=')
            self.assertNotContains(response, '자료 기준일')
        default = self.client.get('/recruitment/', {'q': '검증', 'sort': 'unknown'})
        self.assertEqual(default.context['page_obj'][0].id, 'R-A-00')
        self.assertNotContains(self.client.get('/recruitment/R-D-00/'), '자료 기준일')
        self.login_as('education')
        self.assertEqual(self.client.get('/recruitment/', {'sort': 'result'}).status_code, 200)

    def test_event_contract_excludes_finance_and_preserves_source(self):
        self.login_as('education')
        data = self.client.get('/api/v1/events/EVT-TEST/').json()['data']
        self.assertEqual(data['id'], 'EVT-TEST')
        self.assertEqual(data['documents'][0]['id'], 'DOC-TEST')
        self.assertNotIn('finance', data)
        self.assertNotIn('48000', json.dumps(data))
        self.assertEqual(data['as_of'], '2026-11-26')
        self.assertEqual(data['actions'][0]['review_status'], 'unreviewed')
        self.assertEqual(self.client.get('/api/v1/events/').json()['data'][0]['status'], '행사 완료')
        self.assertEqual(self.client.get('/api/v1/events/EVT-TEST/actions/').json()['data'][0]['id'], self.action.pk)

    def test_missing_zero_unpaid_paid_are_distinct(self):
        self.login_as('ceo')
        rows = {r['department']: r for r in self.client.get('/api/v1/events/EVT-TEST/finance/').json()['data']}
        self.assertIsNone(rows['education']['amount_krw'])
        self.assertIsNone(rows['education']['status'])
        self.assertEqual(rows['finance']['amount_krw'], 0)
        self.assertEqual(rows['finance']['status'], '지급 완료')
        self.assertEqual(rows['operations']['status'], '승인·미지급')
        self.assertEqual(rows['operations']['as_of'], '2026-11-26')
        self.assertContains(self.client.get('/finance/F-education/'), '미기록')
        self.assertContains(self.client.get('/finance/F-finance/'), '0 원')

    def test_only_assignee_with_matching_role_can_review(self):
        for role in ('ceo', 'education', 'finance'):
            self.login_as(role)
            self.assertEqual(self.change({'review_status': 'confirmed'}).status_code, 403)
        self.login_as('operations')
        for status in ('confirmed', 'confirmed', 'dismissed', 'unreviewed'):
            self.assertEqual(self.change({'review_status': status}).json()['data']['review_status'], status)
            self.action.refresh_from_db()
            self.assertEqual(self.action.review_status, status)
        self.doc.refresh_from_db()
        self.event.refresh_from_db()
        self.assertEqual(self.doc.status, '초안')
        self.assertEqual(self.event.status, '행사 완료')
        self.assertEqual(FinanceRecord.objects.get(pk='F-operations').status, '승인·미지급')

    def test_unassigned_and_changed_role_cannot_review(self):
        self.login_as('operations')
        self.action.assignee = None
        self.action.save()
        self.assertEqual(self.change({'review_status': 'confirmed'}).status_code, 403)
        self.action.assignee = self.users['operations']
        self.action.assigned_role = 'education'
        self.action.save()
        self.assertEqual(self.change({'review_status': 'confirmed'}).status_code, 403)

    def test_other_user_same_role_cannot_review(self):
        other = get_user_model().objects.create_user('other')
        Profile.objects.create(user=other, role='operations')
        self.client.force_login(other)
        self.assertEqual(self.change({'review_status': 'confirmed'}).status_code, 403)

    def test_invalid_patch_does_not_mutate(self):
        self.login_as('operations')
        for payload in ({}, [], None, {'review_status': 'done'}, {'review_status': None}, {'review_status': []}, {'review_status': 'confirmed', 'assignee_id': 1}):
            self.assertEqual(self.change(payload).status_code, 400)
        for raw in ('{', b'\xff'):
            self.assertEqual(self.client.patch(f'/api/v1/actions/{self.action.pk}/', data=raw, content_type='application/json').status_code, 400)
        self.assertEqual(self.client.patch(f'/api/v1/actions/{self.action.pk}/', data='review_status=confirmed', content_type='text/plain').status_code, 400)
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, 'unreviewed')

    def test_csrf_required_and_valid_token_works(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/accounts/login/', {'username': 'operations', 'password': self.password}).status_code, 403)
        client.get('/accounts/login/')
        token = client.cookies['csrftoken'].value
        self.assertEqual(client.post('/accounts/login/', {'username': 'operations', 'password': self.password, 'csrfmiddlewaretoken': token}).status_code, 302)
        self.assertEqual(self.change({'review_status': 'confirmed'}, client).status_code, 403)
        token = client.cookies['csrftoken'].value
        response = client.patch(f'/api/v1/actions/{self.action.pk}/', data=json.dumps({'review_status': 'confirmed'}), content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.post('/accounts/logout/').status_code, 403)
        self.assertEqual(client.post('/accounts/logout/', {'csrfmiddlewaretoken': token}).status_code, 302)

    def test_api_missing_and_method_errors(self):
        self.login_as('operations')
        for path in ['/api/v1/events/missing/', '/api/v1/events/missing/finance/', '/api/v1/events/missing/actions/']:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()['error']['code'], 'not_found')
        self.assertEqual(self.client.patch('/api/v1/actions/999999/', data='{}', content_type='application/json').status_code, 404)
        response = self.client.post('/api/v1/events/')
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response['Allow'], 'GET')

    def test_unconfirmed_document_relation_validation(self):
        doc = Document.objects.create(id='UNLINKED', title='확인 필요', department='education')
        self.action.source_document = doc
        with self.assertRaises(ValidationError):
            self.action.full_clean()
        self.login_as('education')
        self.assertNotIn('UNLINKED', self.client.get('/api/v1/events/EVT-TEST/').content.decode())

    def test_seed_is_idempotent_preserves_review_and_marks_synthetic(self):
        call_command('seed_demo', stdout=StringIO())
        seeded = ActionItem.objects.get(event_id='EVT-015')
        seeded.review_status = 'dismissed'
        seeded.save()
        call_command('seed_demo', stdout=StringIO())
        seeded.refresh_from_db()
        self.assertEqual(seeded.review_status, 'dismissed')
        self.assertEqual(ActionItem.objects.filter(event_id='EVT-015').count(), 1)
        self.assertIn('가상', Event.objects.get(pk='EVT-015').source_reference)
        self.assertIsNone(seeded.assignee_id)

    def test_seed_refuses_existing_source(self):
        Event.objects.create(id='EVT-015', title='보존할 행사')
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertEqual(Event.objects.get(pk='EVT-015').title, '보존할 행사')

    def test_create_demo_user_prompts_and_does_not_reset_existing(self):
        generated = secrets.token_urlsafe(24)
        with patch('core.management.commands.create_demo_user.getpass', return_value=generated):
            call_command('create_demo_user', 'demo-local', role='education', display_name='개인 시연', stdout=StringIO())
        user = get_user_model().objects.get(username='demo-local')
        self.assertTrue(user.check_password(generated))
        self.assertEqual(user.profile.role, 'education')
        with self.assertRaises(CommandError):
            call_command('create_demo_user', 'demo-local', role='ceo', display_name='변경 시도', stdout=StringIO())
        user.refresh_from_db()
        self.assertEqual(user.profile.role, 'education')

    def test_bad_password_does_not_leave_user(self):
        with patch('core.management.commands.create_demo_user.getpass', return_value=''):
            with self.assertRaises(CommandError):
                call_command('create_demo_user', 'invalid-user', role='education', display_name='검증', stdout=StringIO())
        self.assertFalse(get_user_model().objects.filter(username='invalid-user').exists())

    def test_approved_readers_see_financial_documents_and_only_assignee_can_change(self):
        document = Document.objects.create(id='FIN-DOC', title='재무 한정 문서', department='finance')
        document.events.add(self.event)
        action = ActionItem.objects.create(event=self.event, description='재무 문서 검토',
            source_document=document, source_excerpt='제한된 재무 근거',
            assignee=self.users['education'], assigned_role='education')
        for role in Role.values:
            self.login_as(role)
            allowed = True
            response = self.client.get('/api/v1/events/EVT-TEST/')
            self.assertEqual('FIN-DOC' in response.content.decode(), allowed)
            self.assertEqual('제한된 재무 근거' in json.dumps(response.json(), ensure_ascii=False), allowed)
            actions = self.client.get('/api/v1/events/EVT-TEST/actions/').json()['data']
            self.assertEqual(action.pk in [row['id'] for row in actions], allowed)
            page = self.client.get('/events/EVT-TEST/')
            self.assertEqual('FIN-DOC' in page.content.decode(), allowed)
        self.login_as('education')
        self.assertEqual(self.client.patch(f'/api/v1/actions/{action.pk}/', data=json.dumps({'review_status': 'confirmed'}), content_type='application/json').status_code, 200)
