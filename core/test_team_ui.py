import secrets
from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .models import ActionItem, Document, Event, FinanceRecord, Profile, Role


class TeamScreenIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.users = {}
        for role in Role.values:
            user = get_user_model().objects.create_user(role, password=cls.password)
            Profile.objects.create(user=user, role=role)
            cls.users[role] = user
        cls.event = Event.objects.create(id='EVT-TEST', title='확인할 행사')
        cls.document = Document.objects.create(id='DOC-TEST', title='확인된 자료', department='operations')
        cls.document.events.add(cls.event)
        cls.action = ActionItem.objects.create(event=cls.event, description='안내 자료 확인',
            assignee=cls.users['operations'], assigned_role='operations', source_document=cls.document,
            source_excerpt='원문 근거')

    def test_team_screen_uses_core_data_and_strict_roles(self):
        for role, user in self.users.items():
            with self.subTest(role=role):
                self.client.force_login(user)
                response = self.client.get('/events/EVT-TEST/')
                self.assertContains(response, '확인할 행사')
                self.assertContains(response, '확인된 자료')
                self.assertContains(response, '원문 근거')
                self.assertContains(response, 'data-update-url', count=1 if role == 'operations' else 0)
                result = self.client.post(f'/events/EVT-TEST/actions/{self.action.pk}/', {'review_status': 'confirmed'})
                self.assertEqual(result.status_code, 302 if role == 'operations' else 403)

    def test_form_requires_csrf_and_matching_assigned_role(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.users['operations'])
        url = f'/events/EVT-TEST/actions/{self.action.pk}/'
        self.assertEqual(client.post(url, {'review_status': 'confirmed'}).status_code, 403)
        self.action.assigned_role = None
        self.action.save(update_fields=['assigned_role'])
        self.client.force_login(self.users['operations'])
        self.assertEqual(self.client.post(url, {'review_status': 'confirmed'}).status_code, 403)

    def test_invalid_status_and_event_do_not_change_record(self):
        self.client.force_login(self.users['operations'])
        self.client.post(f'/events/EVT-TEST/actions/{self.action.pk}/', {'review_status': 'invalid'})
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, 'unreviewed')
        self.assertEqual(self.client.post(f'/events/EVT-OTHER/actions/{self.action.pk}/', {'review_status': 'confirmed'}).status_code, 404)

    def test_login_keeps_signup_link(self):
        self.assertContains(self.client.get('/accounts/login/'), '회원가입')

    def test_event_detail_displays_source_fields_and_preserves_trace(self):
        self.event.event_date = date(2026, 10, 20)
        self.event.as_of = date(2026, 11, 26)
        self.event.status = '원본 운영 상태'
        self.event.source_url = 'https://example.org/event?type=source&page=1'
        self.event.source_reference = 'snapshot.json (sha256:1234)'
        self.event.source_metadata = {'snapshot_sha256': '1234', 'notion': {'source': '<검증>'}}
        self.event.save()

        self.client.force_login(self.users[Role.EDUCATION])
        response = self.client.get('/events/EVT-TEST/')
        self.assertContains(response, '<dt>행사 기준일</dt><dd>2026-10-20</dd>', html=True)
        self.assertContains(response, '<dt>자료 기준일</dt><dd>2026-11-26</dd>', html=True)
        self.assertContains(response, '<dt>원본 상태</dt><dd>원본 운영 상태</dd>', html=True)
        self.assertContains(response, 'href="https://example.org/event?type=source&amp;page=1"')
        trace = response.content.decode().split('<details class="source-trace">', 1)[1].split('</details>', 1)[0]
        self.assertIn(self.event.source_reference, trace)
        self.assertIn('snapshot_sha256', trace)
        self.assertIn('&lt;검증&gt;', trace)

    def test_event_detail_missing_fields_and_unsafe_source_url(self):
        self.event.source_url = 'javascript:alert(1)'
        self.event.save(update_fields=['source_url'])
        self.client.force_login(self.users[Role.EDUCATION])
        response = self.client.get('/events/EVT-TEST/')
        for label in ('행사 기준일', '자료 기준일', '원본 상태'):
            self.assertContains(response, f'<dt>{label}</dt><dd>미기록</dd>', html=True)
        self.assertNotContains(response, 'href="javascript:')
        self.assertContains(response, '<dt>원본 주소</dt><dd>javascript:alert(1)</dd>', html=True)

    def test_event_list_distinguishes_unconfirmed_names_from_linked_materials(self):
        unnamed = Event.objects.create(id='EVT-UNNAMED', title='EVT-UNNAMED')
        self.document.events.add(unnamed)
        FinanceRecord.objects.create(id='F-UNNAMED', event=unnamed, department='finance', source_type='claim')
        Event.objects.create(id='EVT-EMPTY', title=' ')
        self.client.force_login(self.users[Role.EDUCATION])

        response = self.client.get('/', {'q': 'EVT-UNNAMED'})
        self.assertContains(response, '<span class="event-title muted">행사명 미확인</span>', html=True)
        self.assertContains(response, '연결 자료 · 재무 (기록) · 운영 (문서)')
        self.assertNotContains(response, self.event.title)
        self.assertContains(self.client.get('/', {'q': 'EVT-EMPTY'}), '연결 자료 없음')
        self.assertContains(self.client.get('/', {'q': self.event.title}), self.event.title)

    def test_workspace_lists_use_section_covers(self):
        self.client.force_login(self.users[Role.EDUCATION])
        for path, image in (
            ('/', 'cover-operations.jpg'),
            ('/documents/', 'cover-education.jpg'),
            ('/finance/', 'cover-finance.jpg'),
            ('/recruitment/', 'cover-ceo.jpg'),
        ):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, f'/static/core/team/{image}', count=1)

    def test_public_landing_and_protected_login_return(self):
        landing = self.client.get('/')
        self.assertContains(landing, 'href="/accounts/login/"')
        self.assertNotContains(landing, '<small>업무 자료실</small>', html=True)
        self.assertNotContains(landing, self.event.title)
        self.assertNotContains(landing, 'name="password"')

        target = '/events/EVT-TEST/'
        login_url = f'/accounts/login/?next={target}'
        self.assertRedirects(self.client.get(target), login_url)
        self.assertContains(self.client.get(login_url), f'name="next" value="{target}"')
        response = self.client.post('/accounts/login/', {
            'username': 'operations', 'password': self.password, 'next': target,
        })
        self.assertRedirects(response, target)
