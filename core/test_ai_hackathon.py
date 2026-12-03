"""자체 작성 자료: 참가자 모집 검색어가 직원 채용 범위를 넓히지 않는지 검증."""
import hashlib
import json
import os
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from . import ai_agent
from .ai_semantic import approved_documents
from .models import Document, Event, FinanceRecord, Profile


class HackathonScopeTests(TestCase):
    question='내년 상반기 해커톤 준비를 위해 고려할 사항들 알려줘'

    def setUp(self):
        self.user=get_user_model().objects.create_user('scope-test')
        Profile.objects.create(user=self.user,role='education')
        self.events=[]
        for id,title in [('EVT-981','2025 하반기 사내 해커톤'),('EVT-982','2026 하반기 사내 해커톤'),('EVT-983','2026 상반기 신규 채용')]:
            event=Event.objects.create(id=id,title=title,event_date=date(int(title[:4]),5,1))
            doc=Document.objects.create(id='OPS-'+id[-3:],title=title+' 회고',department='operations',
                document_date=event.event_date,body='# 관찰\n한도 소진은 발생하지 않았다.')
            doc.events.add(event);self.events.append(event)
            FinanceRecord.objects.create(id='CLM-'+id[-3:],event=event,department='operations',source_type='claim',
                amount_krw=0 if id=='EVT-982' else None,as_of=date(2026,11,26),status='승인',source_details={'payment_status':'unpaid'})
        self.doc=Document.objects.get(pk='OPS-982')
        edu=Document.objects.create(id='EDU-982',title='중단 조건 실습',department='education',body='# 실습\n중단 조건을 점검한다.')
        edu.events.add(self.events[1])
        self.plan={'purpose':'preparation','query':'해커톤 준비 해커톤 참가자 모집',
            'queries':['해커톤 준비','해커톤 참가자 모집'],'usage':{}}
        clock=patch('core.ai_preparation.timezone.localdate',return_value=date(2026,12,3))
        clock.start();self.addCleanup(clock.stop)
        interpreter=patch('core.ai_semantic.interpret',side_effect=lambda *args:self.plan)
        interpreter.start();self.addCleanup(interpreter.stop)
        env=patch.dict(os.environ,{'AI_APPROVED_SOURCES_FILE':''})
        env.start();self.addCleanup(env.stop)

    def ask(self,q=None):
        with patch('core.ai_agent.call_model',side_effect=AssertionError('unapproved original')):
            return ai_agent.ask(self.user,q or self.question)

    def test_future_half_and_expansion_keep_both_past_hackathons_and_related_education_finance(self):
        result=self.ask();ids={s['id'] for s in result['sources']}
        self.assertTrue({'event:EVT-981','event:EVT-982','document:OPS-981','document:OPS-982','document:EDU-982','finance:CLM-982'}<=ids)
        self.assertFalse(any('983' in id for id in ids))
        self.assertEqual(result['status'],'unavailable')
        self.assertEqual(result['preparation']['target_year'],2027)
        self.assertEqual(result['preparation']['target_half'],'상반기')
        self.assertEqual(next(s['as_of'] for s in result['sources'] if s['id']=='finance:CLM-982'),date(2026,11,26))
        record=FinanceRecord.objects.get(pk='CLM-982')
        self.assertEqual(record.amount_krw,0);self.assertEqual(record.source_details['payment_status'],'unpaid')

    def test_model_cannot_add_employment_topic_but_user_mixed_question_can(self):
        self.plan['query']+=' 직원 채용'
        self.assertFalse(any('983' in s['id'] for s in self.ask()['sources']))
        mixed=self.ask('내년 해커톤과 신규 채용을 연계해 준비할 때 고려할 점')
        self.assertTrue({'event:EVT-981','event:EVT-983','document:OPS-983','finance:CLM-983'}<={s['id'] for s in mixed['sources']})
        self.assertFalse(any('983' in s['id'] for s in self.ask('해커톤 참가자 모집 준비할 때 고려할 점')['sources']))

    def test_lookup_also_limits_document_search_and_explicit_event_id_still_wins(self):
        self.plan['purpose']='lookup'
        result=self.ask('해커톤 회고 내용을 요약해줘')
        self.assertFalse(any('983' in s['id'] for s in result['sources']))
        self.assertTrue(result['sources'])
        explicit=self.ask('EVT-983 준비할 때 고려할 점')
        self.assertIn('event:EVT-983',{s['id'] for s in explicit['sources']})
        self.assertNotIn('event:EVT-982',{s['id'] for s in explicit['sources']})

    def test_all_approved_roles_have_equal_sources_and_direct_access(self):
        baseline=None
        for role in ['ceo','education','finance','operations']:
            Profile.objects.filter(user=self.user).update(role=role);self.user.refresh_from_db()
            result=self.ask();ids={s['id'] for s in result['sources']}
            baseline=ids if baseline is None else baseline;self.assertEqual(ids,baseline)
            self.client.force_login(self.user)
            for source in result['sources']:self.assertEqual(self.client.get(source['href']).status_code,200)
        Profile.objects.filter(user=self.user).update(role=None)
        self.assertEqual(self.client.post('/api/v1/ai/ask/',{'question':self.question},content_type='application/json').status_code,403)

    def test_exact_approval_relative_path_and_verification_failure(self):
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',delete=False) as f:
            json.dump({self.doc.pk:hashlib.sha256(self.doc.body.encode()).hexdigest()},f);path=Path(f.name)
        self.addCleanup(path.unlink)
        with override_settings(BASE_DIR=path.parent),patch.dict(os.environ,{'AI_APPROVED_SOURCES_FILE':path.name}):
            self.assertEqual(approved_documents([self.doc]),[self.doc])
            selection={'selections':[{'source_id':'document:OPS-982','quote':'한도 소진은 발생하지 않았다.',
                'summary':'한도 소진이 발생했습니다.','category':'main'}]}
            with patch('core.ai_agent.call_model',side_effect=[(selection,{}),({'verdicts':[{'claim_id':1,'entailed':False}]},{})]):
                result=ai_agent.ask(self.user,self.question)
            self.assertEqual(result['status'],'unavailable');self.assertEqual(result['preparation']['considerations'],[])
            path.write_text('{broken',encoding='utf-8')
            self.assertEqual(approved_documents([self.doc]),[])
