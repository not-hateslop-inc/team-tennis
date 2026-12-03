import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .models import Document, Profile


class AIQuestionTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user('approved')
        Profile.objects.create(user=self.user,role='operations')
        Document.objects.create(id='OPS-SYNTH',title='<script>source</script>',department='operations',body='원문')

    def test_anonymous_pending_and_method_access(self):
        self.assertEqual(self.client.get('/ai/').status_code,302)
        pending=get_user_model().objects.create_user('pending')
        self.client.force_login(pending)
        self.assertEqual(self.client.get('/ai/').status_code,403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post('/ai/').status_code,405)

    @patch.dict('os.environ',{'AI_EXTERNAL_DATA_APPROVED':'0','OPENAI_API_KEY':'private-test-only'})
    def test_page_reuses_design_safe_document_options_and_external_setting(self):
        self.client.force_login(self.user)
        page=self.client.get('/ai/')
        self.assertContains(page,'외부 전송 설정이 꺼져 있습니다')
        self.assertContains(page,'&lt;script&gt;source&lt;/script&gt;')
        self.assertNotContains(page,'private-test-only')
        self.assertContains(page,'maxlength="1000"')
        self.assertContains(page,'method="post" action="/ai/"')
        self.assertContains(page,'core/ai_question.js')
        self.assertEqual(page.headers['Cache-Control'],'no-store')
        self.assertContains(self.client.get('/'),'href="/ai/"')

    @patch('core.ai_views.ask')
    def test_page_token_works_with_existing_json_api_and_missing_csrf_is_rejected(self,ask):
        ask.return_value={'status':'no_evidence','answer':'근거 없음','sources':[],
                          'sections':{'main':[],'questions':[],'actions':[]},'warnings':[]}
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        client.get('/ai/')
        body=json.dumps({'question':'자료 질문'})
        self.assertEqual(client.post('/api/v1/ai/ask/',body,content_type='application/json').status_code,403)
        response=client.post('/api/v1/ai/ask/',body,content_type='application/json',
                             HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['data']['status'],'no_evidence')
        ask.assert_called_once_with(self.user,'자료 질문',None)
