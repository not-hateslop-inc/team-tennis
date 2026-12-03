import json
from io import StringIO
import os
from datetime import date
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command, CommandError
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase

from .ai_agent import AgentUnavailable, SLOTS, ask, retrieve
from .models import ActionItem, Document, Event, FinanceRecord, Profile


class AgentTests(TestCase):
    def setUp(self):
        cache.clear()
        offline=patch.dict(os.environ,{'AI_SEMANTIC_ENABLED':'0'})
        offline.start();self.addCleanup(offline.stop)
        # 이 클래스의 자체 작성 가상 문서만 전송 승인된 시험 자료로 취급한다.
        approval=patch('core.ai_semantic.approved_documents',side_effect=lambda docs:list(docs))
        approval.start();self.addCleanup(approval.stop)
        self.user = get_user_model().objects.create_user('agent-reader')
        self.profile = Profile.objects.create(user=self.user, role='operations')
        self.client.force_login(self.user)
        self.event = Event.objects.create(id='EVT-011', title='워크숍')
        self.doc = Document.objects.create(id='OPS-TEST', title='워크숍 회고', department='operations',
            source_reference='export/retrospective.md', source_url='https://example.com/original',
            document_date=date(2026, 5, 26), status='기록', body=(
                '# 워크숍 회고\n\n# 주요 내용\nAPI 한도가 소진되어 데모로 대체했다.\n'
                '# 명시된 질문\n키를 분리할까요?\n'
                '# 후속 조치\n| 키 분리 | 김헤슬 | 9월 |\n'))
        self.doc.events.add(self.event)
        self.related = Document.objects.create(id='EDU-TEST', title='실행 제한', department='education',
            source_reference='export/limit.md', body='# 실행 제한\n최대 실행 횟수를 설정한다.')
        self.action = ActionItem.objects.create(event=self.event, description='기존 확인 사항',
            assignee=self.user, assigned_role='operations', source_document=self.doc)

    def post(self, data, client=None):
        return (client or self.client).post('/api/v1/ai/ask/', json.dumps(data), content_type='application/json')

    def selection(self, text='API 한도가 소진되어 데모로 대체했다.', category='main', doc=None):
        return {'source_id': f'document:{(doc or self.doc).pk}', 'quote': text, 'category': category}

    @patch('core.ai_agent.call_model')
    def test_summary_preserves_provenance_questions_and_explicit_actions(self, model):
        model.return_value = ({'selections': [self.selection(), self.selection('키를 분리할까요?', 'questions'),
            self.selection('| 키 분리 | 김헤슬 | 9월 |', 'actions')]}, {'input_tokens': 100})
        response = self.post({'question': '회고 요약', 'document_id': self.doc.pk})
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['status'], 'answered')
        self.assertEqual(data['sources'][0]['source_reference'], self.doc.source_reference)
        self.assertEqual(data['sources'][0]['document_date'], '2026-05-26')
        self.assertEqual(data['sources'][0]['status'], '기록')
        self.assertIsNone(data['sources'][0]['as_of'])
        self.assertEqual(data['sections']['actions'][0]['quote'], '| 키 분리 | 김헤슬 | 9월 |')
        self.assertEqual(data['action_state'], 'selected')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        payload = model.call_args.args[0]
        self.assertFalse(payload['store'])
        self.assertNotIn('tools', payload)
        self.assertLessEqual(payload['max_output_tokens'], 1600)
        self.assertNotIn(self.user.username, json.dumps(payload))

    @patch('core.ai_agent.call_model')
    def test_no_actions_still_summarizes_main_and_questions(self, model):
        self.doc.body = '# 요약\n내용은 유지한다.\n# 질문\n효과가 있었나요?'
        self.doc.save()
        model.return_value = ({'selections': [self.selection('내용은 유지한다.'), self.selection('효과가 있었나요?', 'questions')]}, {})
        result = ask(self.user, '요약', self.doc.pk)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual(result['sections']['actions'], [])
        self.assertEqual(result['action_state'], 'not_recorded_in_recognized_sections')
        self.assertIn('내용은 유지한다.', result['answer'])

    @patch('core.ai_agent.call_model')
    def test_inline_explicit_action_and_exact_title_summary(self, model):
        self.doc.title = '2026 상반기 교육 회고'
        self.doc.body = '# 주요 내용\n회고 내용\n- 조치: 키를 분리한다.'
        self.doc.save()
        self.assertEqual(retrieve(self.user, '2026 상반기 교육 회고 요약')[0], [self.doc])
        model.return_value = ({'selections': [self.selection('회고 내용'),
                              self.selection('- 조치: 키를 분리한다.', 'actions')]}, {})
        result = ask(self.user, '요약', self.doc.pk)
        self.assertEqual(result['action_state'], 'selected')
        self.assertNotIn('후속 행동이 없습니다', result['answer'])

    @patch('core.ai_agent.call_model')
    def test_rejects_hallucinated_quote_source_and_reclassified_action(self, model):
        invalid = [self.selection('담당자는 박헤슬, 12월 5일까지 50000원 지급'),
                   dict(self.selection(), source_id='document:OTHER'), self.selection(category='actions'),
                   self.selection('김헤슬', 'actions'), {'source_id': [], 'quote': 'x', 'category': 'main'}]
        for selected in invalid:
            with self.subTest(selected=selected):
                model.return_value = ({'selections': [self.selection(), selected]}, {})
                result = ask(self.user, '요약', self.doc.pk)
                self.assertEqual(result['status'], 'unavailable')
                self.assertEqual(result['sections'], {'main': [], 'questions': [], 'actions': []})

    @patch('core.ai_agent.call_model')
    def test_missing_id_body_and_too_large_do_not_call_provider(self, model):
        self.assertEqual(ask(self.user, 'OPS-UNAVAILABLE 요약')['status'], 'no_evidence')
        self.assertEqual(ask(self.user, '요약', 'DOES-NOT-EXIST')['status'], 'no_evidence')
        for body in (None, 'x' * 18001):
            self.doc.body = body
            self.doc.save()
            self.assertEqual(ask(self.user, '요약', self.doc.pk)['status'], 'no_evidence')
        model.assert_not_called()

    @patch('core.ai_agent.call_model', side_effect=AgentUnavailable('호출 실패'))
    def test_failure_returns_local_sources_and_no_write(self, model):
        before = (Document.objects.count(), ActionItem.objects.count(), FinanceRecord.objects.count())
        result = ask(self.user, '회고 요약', self.doc.pk)
        self.assertEqual(result['status'], 'unavailable')
        self.assertTrue(result['sources'])
        self.doc.refresh_from_db()
        self.action.refresh_from_db()
        self.assertEqual(self.action.review_status, 'unreviewed')
        self.assertEqual(before, (Document.objects.count(), ActionItem.objects.count(), FinanceRecord.objects.count()))

    def test_exact_source_link_and_explicit_event_mention_not_title_similarity(self):
        self.doc.body += '\n관련 세션: 실행 제한 (limit.md)\n'
        self.doc.save()
        selected, relations, _ = retrieve(self.user, 'OPS-TEST')
        self.assertIn(self.related, selected)
        self.assertEqual(relations[0]['type'], 'explicit_source_link')
        self.assertEqual(relations[0]['to'], 'EDU-TEST')
        self.doc.body = '사건은 EVT-011에서 발생했다.'
        self.doc.events.clear()
        self.doc.save()
        self.assertIn(self.doc, retrieve(self.user, 'EVT-011')[0])
        self.assertEqual(self.doc.events.count(), 0)
        self.assertEqual(retrieve(self.user, 'EVT-01')[0], [])

    def test_all_roles_read_all_sources_personalization_only_changes_tie_order(self):
        self.related.title = self.doc.title = '공통자료'
        self.related.body = self.doc.body = '동일한 내용'
        self.doc.save()
        self.related.save()
        expected = {self.doc.pk, self.related.pk}
        for role in ('ceo', 'operations', 'education', 'finance'):
            self.profile.role = role
            self.profile.save()
            self.assertEqual({doc.pk for doc in retrieve(self.user, '공통자료')[0]}, expected)
        self.profile.role = 'education'
        self.profile.save()
        self.assertEqual(retrieve(self.user, '공통자료')[0][0], self.related)

    @patch('core.ai_agent.call_model')
    def test_finance_values_are_exact_nullable_dated_and_never_added_twice(self, model):
        FinanceRecord.objects.create(id='CLM-TEST', event=self.event, department='finance', source_type='claim',
            amount_krw=48000, status='승인', as_of=date(2026, 11, 26),
            source_details={'payment_status': 'unpaid', 'approved_amount_krw': 48000,
                            'transaction': {'amount_krw': 48000}, 'budget': {'amount_krw': 99999}})
        result = ask(self.user, 'EVT-011 정산 금액')
        self.assertEqual(len(result['facts']), 1)
        self.assertEqual(result['facts'][0]['amount_krw'], 48000)
        self.assertIn('48,000원', result['answer'])
        self.assertIn('2026-11-26', result['answer'])
        self.assertIn('승인 후 미지급', result['answer'])
        self.assertNotIn('99999', result['answer'])
        self.assertNotIn('96000', result['answer'])
        FinanceRecord.objects.filter(pk='CLM-TEST').update(amount_krw=None, status=None)
        result = ask(self.user, 'CLM-TEST 금액')
        self.assertIsNone(result['facts'][0]['amount_krw'])
        self.assertIn('미기록', result['answer'])
        model.assert_not_called()

    @patch('core.ai_agent.balance_summaries')
    @patch('core.ai_agent.call_model')
    def test_balance_uses_verified_integer_calculator_and_hides_unverified_amount(self, model, balance):
        from .models import AccountingRow
        row = AccountingRow.objects.create(sheet='budget', section='summary', source_key='2026H2',
            as_of=date(2026, 11, 26), workbook_sha256='a' * 64)
        balance.return_value = [{'source': row, 'verified': True, 'balance': 110, 'unpaid': 20, 'after_unpaid': 90, 'unreviewed': 5}]
        result = ask(self.user, '잔액 알려줘')
        self.assertIn('110원', result['answer'])
        self.assertEqual(result['balances'][0]['after_unpaid'], 90)
        balance.return_value = [{'source': row, 'verified': False, 'reason': '연결 거래 누락'}]
        result = ask(self.user, '잔액')
        self.assertNotIn('110원', result['answer'])
        self.assertIn('확인 필요', result['answer'])
        model.assert_not_called()

    def test_authentication_approval_method_and_input_boundaries(self):
        anonymous = Client()
        self.assertEqual(self.post({'question': '비밀'}, anonymous).status_code, 401)
        pending = get_user_model().objects.create_user('unapproved', is_staff=True, is_superuser=True)
        anonymous.force_login(pending)
        self.assertEqual(self.post({'question': '비밀'}, anonymous).status_code, 403)
        with self.assertRaises(PermissionDenied):
            ask(pending, '비밀')
        self.assertEqual(self.client.get('/api/v1/ai/ask/').status_code, 405)
        for data in ([], {}, {'question': ''}, {'question': 'x' * 1001}, {'question': 'x', 'user_id': 1},
                     {'question': 'x', 'document_id': []}, {'question': 1}):
            self.assertEqual(self.post(data).status_code, 400)
        self.assertEqual(self.client.post('/api/v1/ai/ask/', '{', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post('/api/v1/ai/ask/', 'x', content_type='text/plain').status_code, 400)
        self.assertEqual(self.client.post('/api/v1/ai/ask/', 'x' * 8193, content_type='application/json').status_code, 400)

    def test_csrf_and_unauthorized_direct_write_are_preserved(self):
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(self.post({'question': '비밀'}, csrf).status_code, 403)
        csrf.get('/accounts/login/')
        token = csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post('/api/v1/ai/ask/', json.dumps({'question': 'OPS-MISSING'}),
                                  content_type='application/json', HTTP_X_CSRFTOKEN=token).status_code, 200)
        self.profile.role = 'finance'
        self.profile.save()
        response = self.client.patch(f'/api/v1/actions/{self.action.pk}/', json.dumps({'review_status': 'confirmed'}),
                                     content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_rate_limit(self):
        for _ in range(5):
            self.assertEqual(self.post({'question': 'OPS-MISSING'}).status_code, 200)
        self.assertEqual(self.post({'question': 'OPS-MISSING'}).status_code, 429)

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-never-return', 'AI_EXTERNAL_DATA_APPROVED': '1'})
    def test_concurrency_and_serialized_input_caps_do_not_call_network(self):
        with patch('core.ai_agent.http.client.HTTPSConnection') as connection:
            SLOTS.acquire()
            SLOTS.acquire()
            try:
                self.assertEqual(ask(self.user, '요약', self.doc.pk)['status'], 'unavailable')
            finally:
                SLOTS.release()
                SLOTS.release()
            self.doc.body = 'a\n' * 8000
            self.doc.save()
            self.assertEqual(ask(self.user, '요약', self.doc.pk)['status'], 'unavailable')
            connection.assert_not_called()

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-never-return', 'OPENAI_MODEL': 'test-model'})
    @patch('core.management.commands.check_ai.http.client.HTTPSConnection')
    def test_status_command_checks_model_without_sending_documents_or_printing_key(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"data":[{"id":"test-model"}]}'
        output = StringIO()
        call_command('check_ai', check_api=True, stdout=output)
        self.assertNotIn('test-secret-never-return', output.getvalue())
        self.assertEqual(connection.return_value.request.call_args.args[:2], ('GET', '/v1/models'))
        self.assertNotIn('body', connection.return_value.request.call_args.kwargs)
        connection.return_value.close.assert_called_once()

    def test_offline_evaluation_requires_approved_user(self):
        with self.assertRaises(CommandError):
            call_command('evaluate_ai_retrieval', 'missing-user', stdout=StringIO())

    @patch.dict(os.environ, {'OPENAI_API_KEY': '', 'AI_EXTERNAL_DATA_APPROVED': '1'})
    def test_no_key_does_not_call_network(self):
        with patch('core.ai_agent.http.client.HTTPSConnection') as connection:
            result = ask(self.user, '요약', self.doc.pk)
            self.assertEqual(result['status'], 'unavailable')
            connection.assert_not_called()

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-never-return', 'AI_EXTERNAL_DATA_APPROVED': '0'})
    def test_external_transfer_requires_local_switch(self):
        with patch('core.ai_agent.http.client.HTTPSConnection') as connection:
            self.assertEqual(ask(self.user, '요약', self.doc.pk)['status'], 'unavailable')
            connection.assert_not_called()

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-never-return', 'AI_EXTERNAL_DATA_APPROVED': '1'})
    @patch('core.ai_agent.http.client.HTTPSConnection')
    def test_provider_timeout_http_error_malformed_and_incomplete_are_sanitized(self, connection):
        for status, content in [(401, b'key leaked'), (429, b'quota'), (200, b'invalid'),
                                (200, b'{"status":"incomplete"}'), (200, b'[]')]:
            conn = connection.return_value
            conn.request.side_effect = None
            response = conn.getresponse.return_value
            response.status = status
            response.read1.side_effect = [content, b'']
            with self.subTest(status=status, content=content):
                result = ask(self.user, '요약', self.doc.pk)
                self.assertEqual(result['status'], 'unavailable')
                self.assertNotIn('test-secret-never-return', json.dumps(result, default=str))
                self.assertEqual(conn.request.call_args.args[:2], ('POST', '/v1/responses'))
                self.assertEqual(connection.call_args.args[0], 'api.openai.com')
        connection.return_value.request.side_effect = TimeoutError('test-secret-never-return')
        result = ask(self.user, '요약', self.doc.pk)
        self.assertNotIn('test-secret-never-return', json.dumps(result, default=str))

    @patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-never-return', 'AI_EXTERNAL_DATA_APPROVED': '1'})
    @patch('core.ai_agent.http.client.HTTPSConnection')
    def test_provider_success_is_parsed_without_sdk_and_without_retries(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        body = {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text',
            'text': json.dumps({'selections': [self.selection()]})}]}], 'usage': {'input_tokens': 100, 'output_tokens': 20}}
        response.read1.side_effect = [json.dumps(body).encode(), b'']
        result = ask(self.user, '요약', self.doc.pk)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual(result['usage']['input_tokens'], 100)
        connection.return_value.request.assert_called_once()
