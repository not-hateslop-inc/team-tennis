import secrets

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .models import ActionItem, Document, Event, Profile, Role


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
