"""동일한 자체 작성 원문과 모의 모델로 질문 우선·역할별 관심 순서·동등 권한 검증."""
import json
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from . import ai_agent
from .ai_personalization import FOCUS
from .ai_guard import validate_summary
from .models import Document, Event, FinanceRecord, Profile, ActionItem


class PersonalizationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user=get_user_model().objects.create_user('perspective-test')
        self.profile=Profile.objects.create(user=self.user,role='operations',requested_department='finance')
        self.quotes={
            'operations':'발표 자료 접수가 늦어 진행표 갱신이 지연됐다.',
            'education':'실습 환경이 서로 달라 학습자 피드백을 모았다.',
            'finance':'정산 근거가 빠져 비용 검토를 보류했다.',
            'ceo':'부서 간 의사결정 기준이 달라 전사 목표를 다시 검토했다.',
        }
        self.doc=Document.objects.create(id='OPS-PERSPECTIVE',title='가상 통합 업무 회고',department='operations',
            document_date=date(2026,10,1),status='기록',body='# 관찰\n'+'\n'.join(self.quotes.values()))
        self.event=Event.objects.create(id='EVT-971',title='가상 사내 해커톤',event_date=date(2026,10,1))
        self.doc.events.add(self.event)
        self.action=ActionItem.objects.create(event=self.event,description='기존 검토',review_status='confirmed')
        FinanceRecord.objects.create(id='CLM-PERSPECTIVE',event=self.event,department='operations',source_type='claim',
            amount_krw=0,status='승인',as_of=date(2026,11,26),source_details={'payment_status':'unpaid'})
        for target in [patch.dict('os.environ',{'AI_SEMANTIC_ENABLED':'0'}),
                       patch('core.ai_semantic.approved_documents',side_effect=lambda docs:list(docs)),
                       patch('core.ai_agent.http.client.HTTPSConnection',side_effect=AssertionError('network forbidden'))]:
            target.start();self.addCleanup(target.stop)

    def role(self,role):
        self.profile.role=role;self.profile.save(update_fields=['role']);self.user.refresh_from_db()

    def provider(self,queries=None,verify=True):
        quotes=list(queries or self.quotes.values())
        return [({'selections':[{'source_id':'document:'+self.doc.pk,'quote':q,'summary':q,'category':'main'} for q in quotes]},{}),
                ({'verdicts':[{'claim_id':i+1,'entailed':verify} for i in range(len(quotes))]}, {})]

    def test_four_roles_same_facts_and_sources_different_focus_and_first_evidence(self):
        facts=[];pools=[];source_sets=[]
        for role in FOCUS:
            self.role(role)
            with patch('core.ai_agent.call_model',side_effect=self.provider()) as model:
                result=ai_agent.ask(self.user,'전체 내용을 요약해줘',self.doc.pk)
            self.assertEqual(result['status'],'answered')
            self.assertEqual(result['personalization']['role'],role)
            self.assertEqual(result['personalization']['mode'],'role_context')
            self.assertEqual(result['sections']['main'][0]['quote'],self.quotes[role])
            self.assertTrue(result['answer'].startswith(FOCUS[role][0]))
            facts.append({i['summary'] for i in result['sections']['main']})
            source_sets.append({(s['id'],s['sha256']) for s in result['sources']})
            payload=json.loads(model.call_args_list[0].args[0]['input'])
            self.assertEqual(payload['role_context']['role'],role)
            self.assertTrue(payload['role_context']['question_first'])
            self.assertNotIn(self.user.username,json.dumps(payload))
            units=payload['sources']['document:'+self.doc.pk]
            self.assertEqual(units[0]['text'],self.quotes[role])
            pools.append({(u['line'],u['text'],u['category']) for u in units})
            for item in result['sections']['main']:
                self.assertEqual(self.doc.body.splitlines()[item['line']-1],item['quote'])
        self.assertTrue(all(x==facts[0] for x in facts))
        self.assertTrue(all(x==pools[0] for x in pools))
        self.assertTrue(all(x==source_sets[0] for x in source_sets))
        self.action.refresh_from_db();self.assertEqual(self.action.review_status,'confirmed')

    def test_explicit_question_beats_role_and_excluded_focus_is_not_promoted(self):
        self.role('finance')
        with patch('core.ai_agent.call_model',side_effect=self.provider()):
            result=ai_agent.ask(self.user,'금액 말고 실습 환경과 학습자 피드백만 요약해줘',self.doc.pk)
        self.assertEqual(result['sections']['main'][0]['quote'],self.quotes['education'])
        self.assertEqual(result['personalization']['mode'],'question_first')
        self.role('ceo')
        with patch('core.ai_agent.call_model',side_effect=self.provider()):
            result=ai_agent.ask(self.user,'운영 관점으로 전체 요약',self.doc.pk)
        self.assertEqual(result['sections']['main'][0]['quote'],self.quotes['operations'])
        self.assertEqual(result['personalization']['role'],'ceo')

    def test_model_can_select_relevant_evidence_from_same_pool_before_output_ordering(self):
        pools=[]
        for role in FOCUS:
            self.role(role)
            def provider(payload,**kwargs):
                if payload['text']['format']['name']=='claim_verification':
                    return {'verdicts':[{'claim_id':1,'entailed':True}]},{}
                data=json.loads(payload['input']);units=data['sources']['document:'+self.doc.pk]
                pools.append({u['text'] for u in units})
                quote=units[0]['text']
                return {'selections':[{'source_id':'document:'+self.doc.pk,'quote':quote,'summary':quote,'category':'main'}]},{}
            with patch('core.ai_agent.call_model',side_effect=provider):
                result=ai_agent.ask(self.user,'전체 내용을 요약',self.doc.pk)
            self.assertEqual(result['sections']['main'][0]['quote'],self.quotes[role])
        self.assertTrue(all(p==pools[0] for p in pools))

    def test_no_role_evidence_or_failed_verification_does_not_create_role_facts(self):
        self.role('finance')
        with patch('core.ai_agent.call_model',side_effect=self.provider([self.quotes['education']])):
            result=ai_agent.ask(self.user,'전체 요약',self.doc.pk)
        self.assertEqual(result['personalization']['mode'],'common_evidence')
        self.assertEqual(result['personalization']['source_ids'],[])
        with patch('core.ai_agent.call_model',side_effect=self.provider([self.quotes['finance']])):
            result=ai_agent.ask(self.user,'실습 환경만 요약',self.doc.pk)
        self.assertEqual(result['personalization']['mode'],'common_evidence')
        self.assertEqual(result['personalization']['source_ids'],[])
        self.assertIn('질문하신 관심사',result['answer'])
        with patch('core.ai_agent.call_model',side_effect=self.provider([self.quotes['finance']],False)):
            result=ai_agent.ask(self.user,'전체 요약',self.doc.pk)
        self.assertEqual(result['status'],'unavailable')
        self.assertNotIn('personalization',result)

    def test_preparation_keeps_focus_note_and_original_claim_links(self):
        self.role('education')
        with patch('core.ai_agent.call_model',side_effect=self.provider(list(self.quotes.values())[:3])):
            result=ai_agent.ask(self.user,'준비할 때 고려할 점',self.doc.pk)
        self.assertTrue(result['answer'].startswith('교육 관점'))
        self.assertEqual(result['preparation']['considerations'][0]['fact'],self.quotes['education'])
        self.assertEqual(result['preparation']['considerations'][0]['source_id'],'document:'+self.doc.pk)
        self.assertEqual(result['personalization']['claim_ids'],[2])

    def test_finance_facts_are_identical_and_zero_is_not_changed_by_framing(self):
        facts=[];answers=[]
        for role in FOCUS:
            self.role(role)
            with patch('core.ai_agent.call_model') as model:
                result=ai_agent.ask(self.user,'CLM-PERSPECTIVE 금액과 지급 상태')
            model.assert_not_called()
            facts.append((result['facts'],result['balances']))
            answers.append(result['answer'])
            self.assertEqual(result['facts'][0]['amount_krw'],0)
            self.assertEqual(result['facts'][0]['payment_status'],'unpaid')
            self.assertEqual(result['personalization']['source_ids'],['finance:CLM-PERSPECTIVE'])
        self.assertTrue(all(x==facts[0] for x in facts));self.assertEqual(len(set(answers)),4)

    def test_equal_read_api_rejects_spoofed_role_and_pending_account(self):
        for role in FOCUS:
            self.role(role);self.client.force_login(self.user)
            self.assertEqual(self.client.get('/documents/'+self.doc.pk+'/').status_code,200)
            self.assertEqual(self.client.get('/finance/CLM-PERSPECTIVE/').status_code,200)
            with patch('core.ai_agent.call_model',side_effect=self.provider()):
                response=self.client.post('/api/v1/ai/ask/',{'question':'전체 요약','document_id':self.doc.pk},content_type='application/json')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['data']['personalization']['role'],role)
        self.assertEqual(self.client.post('/api/v1/ai/ask/',{'question':'요약','role':'ceo'},content_type='application/json').status_code,400)
        self.role(None)
        with patch('core.ai_agent.call_model') as model:
            self.assertEqual(self.client.post('/api/v1/ai/ask/',{'question':'전체 요약'},content_type='application/json').status_code,403)
        model.assert_not_called()

    def test_api_quota_cannot_be_recast_as_budget_even_if_model_would_verify_it(self):
        self.role('finance')
        quote='API 사용 한도 소진으로 인한 프로그램 대체는 발생하지 않았다.'
        self.doc.body='# 관찰\n'+quote;self.doc.save()
        output={'selections':[{'source_id':'document:'+self.doc.pk,'quote':quote,
            'summary':'예산 한도 소진으로 인한 프로그램 대체는 발생하지 않았다.','category':'main'}]}
        with patch('core.ai_agent.call_model',side_effect=[(output,{}),({'verdicts':[{'claim_id':1,'entailed':True}]},{})]) as model:
            result=ai_agent.ask(self.user,'전체 내용 요약',self.doc.pk)
        self.assertEqual(result['status'],'unavailable')
        self.assertEqual(model.call_count,1)
        self.assertNotIn('예산 한도',result['answer'])
        self.assertEqual(json.loads(model.call_args.args[0]['input'])['role_context']['preferred_evidence'],[])
        self.assertFalse(validate_summary('잔액 소진은 없었습니다.',quote))
        self.assertFalse(validate_summary('승인은 완료되지 않았습니다.',quote))
        self.assertTrue(validate_summary('예산 승인 여부는 미기록입니다.','예산 승인 여부는 미기록입니다.'))
        self.assertTrue(validate_summary('2026년 API 사용 한도 소진은 발생하지 않았다.',quote,source_date='2026-10-01',source_title='2026 행사 회고'))
        self.assertFalse(validate_summary('2026년 행사에서는 대체하지 않았다.',quote,source_date='2026-10-01',source_title='2025 행사 회고'))
        self.assertTrue(validate_summary('2026년 작성된 문서에 API 한도 소진은 없다고 기록했다.',quote,source_date='2026-10-01'))
        self.assertFalse(validate_summary('2027년 API 사용 한도 소진은 발생하지 않았다.',quote,source_date='2026-10-01'))
        self.assertFalse(validate_summary('2026명이 참여했다.',quote,source_date='2026-10-01'))
        self.assertFalse(validate_summary('2026원이 남았다.',quote,source_date='2026-10-01'))
        for amount in ['$70','70 USD','70달러','€70']:
            self.assertFalse(validate_summary(amount+'로 관리합니다.','사용량 70%에 알림을 설정합니다.'))

    def test_preferred_refs_follow_question_and_source_dates_reach_both_model_stages(self):
        self.role('finance')
        with patch('core.ai_agent.call_model',side_effect=self.provider()) as model:
            ai_agent.ask(self.user,'실습 환경만 요약',self.doc.pk)
        generation=json.loads(model.call_args_list[0].args[0]['input'])
        preferred=generation['role_context']['preferred_evidence']
        self.assertTrue(preferred)
        self.assertEqual(self.doc.body.splitlines()[preferred[0]['line']-1],self.quotes['education'])
        self.assertEqual(preferred[0]['source_id'],'document:'+self.doc.pk)
        self.assertEqual(generation['source_metadata']['document:'+self.doc.pk]['document_date'],'2026-10-01')
        self.assertEqual({c['source_date'] for c in json.loads(model.call_args_list[1].args[0]['input'])},{'2026-10-01'})
