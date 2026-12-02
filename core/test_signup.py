import secrets
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.test import Client, TestCase

from .models import ActionItem, Event, FinanceRecord, Profile, RecruitmentRecord
from .permissions import actions_for, documents_for, finance_for, role_for


class SignupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.event = Event.objects.create(id='EVT-SIGNUP', title='업무 행사')
        for department in ('education', 'operations', 'finance'):
            FinanceRecord.objects.create(id='FIN-' + department, event=cls.event, department=department,
                amount_krw=98123, source_type='test', source_reference='제한된 재무 출처')
        RecruitmentRecord.objects.create(id='REC-SIGNUP', title='제한된 채용 제목', detail='제한된 채용 상세')
        cls.action = ActionItem.objects.create(event=cls.event, description='내부 확인 사항')

    def setUp(self):
        self.password = secrets.token_urlsafe(24)
        self.payload = {'username': 'new-person', 'first_name': '가입 사용자', 'department': 'finance',
                        'password1': self.password, 'password2': self.password}

    def signup(self, **changes):
        return self.client.post('/accounts/signup/', {**self.payload, **changes})

    def approve(self, role='education', username='new-person'):
        call_command('approve_user', username, role=role, stdout=StringIO())

    def test_signup_form_and_login_link(self):
        response = self.client.get('/accounts/signup/')
        for name in ('username', 'first_name', 'department', 'password1', 'password2', 'csrfmiddlewaretoken'):
            self.assertContains(response, f'name="{name}"')
        self.assertNotContains(response, 'name="role"')
        self.assertContains(self.client.get('/accounts/login/'), '/accounts/signup/')
        self.assertEqual(self.client.patch('/accounts/signup/').status_code, 405)

    def test_success_hashes_password_creates_pending_profile_and_does_not_auto_login(self):
        response = self.signup()
        self.assertRedirects(response, '/accounts/login/')
        user = get_user_model().objects.get(username='new-person')
        self.assertEqual(user.first_name, '가입 사용자')
        self.assertTrue(user.check_password(self.password))
        self.assertNotEqual(user.password, self.password)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.profile.requested_department, 'finance')
        self.assertIsNone(user.profile.role)
        self.assertIsNone(role_for(user))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/api/v1/me/').status_code, 401)

    def test_invalid_fields_passwords_and_departments_do_not_create_accounts(self):
        for changes in (
            {'username': ''}, {'username': 'bad name'}, {'username': 'a' * 151},
            {'first_name': ''}, {'first_name': '   '}, {'first_name': '이' * 151},
            {'department': ''}, {'department': 'ceo'}, {'department': 'unrecognized'},
            {'password1': ''}, {'password2': ''}, {'password2': secrets.token_urlsafe(24)},
            {'password1': '1' * 4, 'password2': '1' * 4},
        ):
            with self.subTest(changes=list(changes)):
                response = self.signup(**changes)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                self.assertEqual(get_user_model().objects.count(), 0)
                self.assertEqual(Profile.objects.count(), 0)
                self.assertNotContains(response, self.password)

    def test_duplicate_username_does_not_change_existing_account(self):
        self.signup()
        user = get_user_model().objects.get(username='new-person')
        original_hash = user.password
        for username in ('new-person', 'NEW-PERSON'):
            response = self.signup(username=username)
            self.assertEqual(response.status_code, 200)
            self.assertIn('username', response.context['form'].errors)
        user.refresh_from_db()
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(user.password, original_hash)
        self.assertIsNone(user.profile.role)

    def test_privileged_fields_are_ignored_even_when_requesting_finance_department(self):
        self.signup(role='ceo', requested_department='operations', is_staff='true', is_superuser='true', is_active='true', user_permissions='all')
        user = get_user_model().objects.get(username='new-person')
        self.assertIsNone(user.profile.role)
        self.assertEqual(user.profile.requested_department, 'finance')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.client.force_login(user)
        self.assertEqual(self.client.get('/api/v1/events/EVT-SIGNUP/finance/?role=ceo').status_code, 403)
        self.assertEqual(self.client.post('/accounts/approve/', {'role': 'ceo'}).status_code, 404)

    def test_signup_and_profile_save_are_atomic(self):
        with patch('core.accounts.Profile.objects.create', side_effect=IntegrityError('simulated')):
            response = self.signup()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertEqual(Profile.objects.count(), 0)
        self.assertNotContains(response, 'simulated')

    def test_duplicate_race_returns_form_error(self):
        with patch('core.accounts.SignupForm.save', side_effect=IntegrityError('simulated race')):
            response = self.signup()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotContains(response, 'simulated race')

    def test_signup_csrf_required_and_valid_token_works(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/accounts/signup/', self.payload).status_code, 403)
        self.assertFalse(get_user_model().objects.exists())
        client.get('/accounts/signup/')
        token = client.cookies['csrftoken'].value
        response = client.post('/accounts/signup/', self.payload, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(get_user_model().objects.get().profile.role)

    def test_pending_login_all_business_queries_and_review_updates_are_denied(self):
        self.signup()
        response = self.client.post('/accounts/login/', {'username': 'new-person', 'password': self.password})
        self.assertEqual(response.status_code, 302)
        response = self.client.get('/')
        self.assertContains(response, '역할 승인 대기', status_code=403)
        self.assertContains(response, '/accounts/logout/', status_code=403)
        for path in ('/events/EVT-SIGNUP/', '/finance/FIN-finance/', '/recruitment/REC-SIGNUP/',
                     '/api/v1/me/', '/api/v1/events/', '/api/v1/events/EVT-SIGNUP/',
                     '/api/v1/events/EVT-SIGNUP/finance/', '/api/v1/events/EVT-SIGNUP/actions/'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403)
                self.assertNotIn('98123', response.content.decode())
                self.assertNotIn('제한된', response.content.decode())
                self.assertNotIn('내부 확인 사항', response.content.decode())
                if path.startswith('/api/'):
                    self.assertEqual(response.json()['error']['code'], 'forbidden')
        user = get_user_model().objects.get(username='new-person')
        self.assertFalse(finance_for(user).exists())
        self.assertFalse(documents_for(user).exists())
        self.assertFalse(actions_for(user).exists())
        self.action.assignee = user
        self.action.assigned_role = 'finance'
        self.action.save()
        response = self.client.patch(f'/api/v1/actions/{self.action.pk}/', data='{"review_status":"confirmed"}', content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, 'unreviewed')
        self.assertRedirects(self.client.post('/accounts/logout/'), '/accounts/login/')

    def test_selecting_each_department_does_not_grant_any_role(self):
        for department in ('education', 'finance', 'operations'):
            self.signup(username=department, department=department)
            user = get_user_model().objects.get(username=department)
            self.assertEqual(user.profile.requested_department, department)
            self.assertIsNone(role_for(user))
            self.assertFalse(finance_for(user).exists())

    def test_local_approval_is_explicit_and_current_session_gains_only_approved_scope(self):
        self.signup()
        user = get_user_model().objects.get(username='new-person')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/api/v1/me/').status_code, 403)
        password_hash = user.password
        self.approve('education')
        data = self.client.get('/api/v1/me/').json()['data']
        self.assertEqual(data['role'], 'education')
        rows = self.client.get('/api/v1/events/EVT-SIGNUP/finance/').json()['data']
        self.assertEqual({r['department'] for r in rows}, {'education','finance','operations'})
        self.assertEqual(self.client.get('/finance/FIN-finance/').status_code, 200)
        self.assertEqual(self.client.get('/recruitment/REC-SIGNUP/').status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.password, password_hash)
        self.assertEqual(user.profile.requested_department, 'finance')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.approve('education')
        self.assertEqual(Profile.objects.get(user=user).role, 'education')
        with self.assertRaises(CommandError):
            self.approve('ceo')
        self.assertEqual(Profile.objects.get(user=user).role, 'education')

    def test_approval_ceo_and_finance_must_be_given_by_local_command(self):
        for role in ('ceo', 'finance'):
            self.signup(username=role, department='education')
            user = get_user_model().objects.get(username=role)
            self.assertFalse(finance_for(user).exists())
            self.approve(role, username=role)
            user.refresh_from_db()
            self.assertEqual(role_for(user), role)
            self.assertEqual(finance_for(user).count(), 3)

    def test_approval_rejects_unknown_inactive_and_profileless_users(self):
        with self.assertRaises(CommandError):
            self.approve(username='missing')
        get_user_model().objects.create_user('without-profile')
        with self.assertRaises(CommandError):
            self.approve(username='without-profile')
        self.signup()
        user = get_user_model().objects.get(username='new-person')
        user.is_active = False
        user.save()
        with self.assertRaises(CommandError):
            self.approve()
        self.assertIsNone(Profile.objects.get(user=user).role)
        self.assertFalse(self.client.login(username='new-person', password=self.password))

    def test_authenticated_user_cannot_create_another_account_via_signup(self):
        self.signup()
        user = get_user_model().objects.get(username='new-person')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/accounts/signup/').status_code, 302)
        self.assertEqual(self.signup(username='another-person').status_code, 302)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_existing_demo_user_and_login_are_preserved(self):
        generated = secrets.token_urlsafe(24)
        with patch('core.management.commands.create_demo_user.getpass', return_value=generated):
            call_command('create_demo_user', 'existing-demo', role='operations', display_name='기존 시연', stdout=StringIO())
        self.signup()
        user = get_user_model().objects.get(username='existing-demo')
        self.assertEqual(user.profile.role, 'operations')
        self.assertIsNone(user.profile.requested_department)
        self.assertTrue(self.client.login(username='existing-demo', password=generated))
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/me/').json()['data']['role'], 'operations')
