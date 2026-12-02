from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from .models import Document, EventDocument, ReviewAction, ReviewEvent
from .views import event_documents


class ReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.assignee = users.create_user(username='reviewer', first_name='박헤슬')
        cls.other_user = users.create_user(username='reader')
        cls.event = ReviewEvent.objects.create(id='EVT-015', title='2026 하반기 사내 해커톤')
        cls.other_event = ReviewEvent.objects.create(id='EVT-999', title='별도 행사')
        cls.document = Document.objects.create(
            id='OPS-TEST',
            title='테스트 기록',
            department=Document.Department.OPERATIONS,
            status='초안',
            source_as_of=date(2026, 11, 26),
            source_url='https://example.test/source',
        )
        cls.evidence = EventDocument.objects.create(
            event=cls.event, document=cls.document, relation=EventDocument.Relation.VERIFIED,
        )
        cls.action = ReviewAction.objects.create(
            event=cls.event,
            description='발표 자료 확인',
            assignee=cls.assignee,
            evidence=cls.evidence,
            source_excerpt='발표 자료 회수 여부 점검',
        )
        cls.unassigned = ReviewAction.objects.create(event=cls.event, description='환경 점검')
        cls.other_action = ReviewAction.objects.create(event=cls.other_event, description='별도 행사 확인')

    def setUp(self):
        self.page = reverse('reviews:event-review', args=[self.event.pk])
        self.document_url = reverse('reviews:document-detail', args=[self.event.pk, self.evidence.pk])
        self.list_url = reverse('reviews:action-list', args=[self.event.pk])
        self.update_url = reverse('reviews:action-update', args=[self.action.pk])
        self.form_url = reverse('reviews:review-form', args=[self.event.pk, self.action.pk])

    def patch(self, client, url=None, payload=None, **headers):
        if payload is None:
            payload = {'review_status': 'confirmed'}
        return client.patch(url or self.update_url, payload, content_type='application/json', **headers)

    def assert_state(self, expected):
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, expected)

    def test_anonymous_browser_redirect_and_api_401(self):
        self.assertRedirects(self.client.get(self.page), f'/accounts/login/?next={self.page}')
        self.assertRedirects(self.client.get(self.document_url), f'/accounts/login/?next={self.document_url}')
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'unauthenticated')
        response = self.patch(Client(enforce_csrf_checks=True))
        self.assertEqual(response.status_code, 401)
        self.assert_state('unreviewed')

    def test_read_only_user_sees_evidence_but_no_edit_form(self):
        self.client.force_login(self.other_user)
        response = self.client.get(self.page)
        for value in ('OPS-TEST', self.document_url, '초안', '미기록', '담당 확인 필요'):
            self.assertContains(response, value)
        self.assertNotContains(response, self.document.source_url)
        self.assertNotContains(response, 'data-update-url')
        self.assertNotContains(response, self.other_action.description)
        actions = self.client.get(self.list_url).json()['data']
        self.assertEqual([item['id'] for item in actions], [self.action.pk, self.unassigned.pk])
        self.assertEqual(actions[0]['source_document_id'], 'OPS-TEST')
        self.assertEqual(actions[0]['source_excerpt'], self.action.source_excerpt)
        self.assertIsNone(actions[1]['assignee_id'])
        self.assertIsNone(actions[1]['source_document_id'])

    def test_document_detail_renders_a_summary_and_plain_source_information(self):
        Document.objects.filter(pk=self.document.pk).update(summary='준비 기록을 정리했습니다.\n\n<em>원문 점검</em>')
        self.client.force_login(self.other_user)
        response = self.client.get(f'{self.document_url}?department=operations')
        for value in ('정리 내용', '준비 기록을 정리했습니다.', '&lt;em&gt;원문 점검&lt;/em&gt;',
                      '연결 확인됨', '2026-11-26', '출처 주소', self.document.source_url,
                      f'{self.page}?department=operations#materials'):
            self.assertContains(response, value)
        self.assertNotContains(response, f'href="{self.document.source_url}"')

    def test_document_detail_requires_the_matching_event(self):
        self.client.force_login(self.assignee)
        wrong_event = reverse('reviews:document-detail', args=[self.other_event.pk, self.evidence.pk])
        self.assertEqual(self.client.get(wrong_event).status_code, 404)
        self.assertEqual(self.client.post(self.document_url).status_code, 405)
        self.assertContains(self.client.get(self.document_url), '아직 등록된 정리 내용이 없습니다.')

    def test_assignee_can_persist_all_states_and_repeat_patch(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.assignee)
        page = client.get(self.page)
        self.assertContains(page, 'data-update-url')
        csrf = client.cookies['csrftoken'].value
        for status in ('confirmed', 'confirmed', 'dismissed', 'unreviewed'):
            with self.subTest(status=status):
                response = self.patch(client, payload={'review_status': status}, HTTP_X_CSRFTOKEN=csrf)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['data']['review_status'], status)
                self.assert_state(status)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, '초안')
        self.assertIsNone(self.document.document_date)

    def test_direct_updates_forbidden_for_other_users_and_unassigned_items(self):
        self.client.force_login(self.other_user)
        self.assertEqual(self.patch(self.client).status_code, 403)
        self.assertEqual(self.client.post(self.form_url, {'review_status': 'dismissed'}).status_code, 403)
        self.client.force_login(self.assignee)
        url = reverse('reviews:action-update', args=[self.unassigned.pk])
        self.assertEqual(self.patch(self.client, url).status_code, 403)
        self.assert_state('unreviewed')

    def test_csrf_required_for_api_and_form(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.assignee)
        response = self.patch(client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error']['code'], 'forbidden')
        self.assertEqual(client.post(self.form_url, {'review_status': 'dismissed'}).status_code, 403)
        self.assert_state('unreviewed')

    def test_form_fallback_redirect_and_event_scope(self):
        self.client.force_login(self.assignee)
        redirect = self.client.post(self.form_url, {'review_status': 'dismissed'})
        self.assertRedirects(redirect, f'{self.page}#action-{self.action.pk}')
        self.assert_state('dismissed')
        wrong_event = reverse('reviews:review-form', args=[self.other_event.pk, self.action.pk])
        self.assertEqual(self.client.post(wrong_event, {'review_status': 'confirmed'}).status_code, 404)
        self.assert_state('dismissed')

    def test_input_method_and_missing_target_errors(self):
        self.client.force_login(self.assignee)
        for invalid in (
            {}, {'review_status': 'done'}, {'review_status': ['confirmed']},
            {'review_status': 'confirmed', 'assignee_id': self.other_user.pk}, 'not-json',
        ):
            with self.subTest(invalid=invalid):
                response = self.patch(self.client, payload=invalid)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()['error']['code'], 'invalid_request')
        self.assertEqual(self.client.get(self.update_url).status_code, 405)
        self.assertEqual(self.client.post(self.list_url).status_code, 405)
        self.assertEqual(self.patch(self.client, reverse('reviews:action-update', args=[999])).status_code, 404)
        self.assertEqual(self.client.get(reverse('reviews:action-list', args=['EVT-404'])).status_code, 404)
        self.assert_state('unreviewed')

    def test_candidates_hidden_from_verified_lookup_and_never_used_as_evidence(self):
        self.evidence.relation = EventDocument.Relation.CANDIDATE
        self.evidence.save(update_fields=['relation'])
        self.assertFalse(event_documents(self.event.pk).exists())
        self.action.refresh_from_db()
        with self.assertRaises(ValidationError):
            self.action.full_clean()
        self.client.force_login(self.assignee)
        self.assertContains(self.client.get(self.page), '행사 연결 확인이 필요한 자료')
        self.assertContains(self.client.get(self.document_url), '연결 확인 필요')
        self.assertNotContains(self.client.get(f'{self.page}?department=education'), 'OPS-TEST')
        action = self.client.get(self.list_url).json()['data'][0]
        self.assertIsNone(action['source_document_id'])
        self.assertIsNone(action['source_excerpt'])

    def test_seed_preserves_review_state_and_does_not_assert_relationships(self):
        document = Document.objects.create(
            id='EDU-2026-H2-11', title='LLM Agent 미니 해커톤', department=Document.Department.EDUCATION,
        )
        call_command('seed_review_demo', assignee=self.assignee.get_username(), stdout=StringIO())
        document.refresh_from_db()
        self.assertIn('심화 교육 세션', document.summary)
        document.summary = '원문을 확인해 직접 정리했습니다.'
        document.save(update_fields=['summary'])
        demo = ReviewAction.objects.get(demo_key='evt-015-presentation-materials')
        self.assertIsNone(demo.source_document)
        self.assertEqual(demo.assignee, self.assignee)
        self.assertEqual(event_documents(self.event.pk).count(), 1)
        self.assertEqual(event_documents(self.event.pk, verified_only=False).count(), 3)
        demo.review_status = ReviewAction.Status.CONFIRMED
        demo.save(update_fields=['review_status'])
        call_command('seed_review_demo', assignee=self.other_user.get_username(), stdout=StringIO())
        demo.refresh_from_db()
        document.refresh_from_db()
        self.assertEqual(document.summary, '원문을 확인해 직접 정리했습니다.')
        self.assertEqual(demo.review_status, 'confirmed')
        self.assertEqual(demo.assignee, self.assignee)
        self.assertEqual(ReviewAction.objects.filter(demo_key__isnull=False).count(), 2)
