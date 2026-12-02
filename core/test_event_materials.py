"""자체 작성한 원본 스냅샷으로 등록·출처 보존·재실행을 검증한다."""
import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from . import test_accounting_import as fixtures
from .models import ActionItem, Document, Event, FinanceRecord, Profile


class EventMaterialsTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source=Path(self.temp.name)/'synthetic.xlsx'
        fixtures.AccountingImportTests.make_source(self)
        call_command('import_accounting',source=self.source,stdout=StringIO())
        self.original_event=Event.objects.values().get(pk='EVT-015')
        self.original_finance=list(FinanceRecord.objects.order_by('pk').values())
        self.user=get_user_model().objects.create_user('reviewer',first_name='운영 담당')
        Profile.objects.create(user=self.user,role='operations')
        Document.objects.create(id='EDU-SYNTH',title='교육 원본',department='education',body='교육 본문')
        url='https://example.notion.site/event'
        excerpt='운영 담당이 문서 점검을 진행합니다.'
        self.payload={'version':1,'events':[{'id':'EVT-015','title':'원본 행사','event_date':'2026-10-24',
            'status':'완료','source_url':url,'metadata':{'EVT-ID':'EVT-015'}}],
            'documents':[{'id':'OPS-SYNTH','title':'원본 회고','document_date':'2026-10-27','status':'기록',
                'source_url':'https://example.notion.site/document','body':'# 원본 회고\n\nEDU-SYNTH를 준비 자료로 참고합니다.\n\n'+excerpt,
                'metadata':{'문서 ID':'OPS-SYNTH','문서 유형':'회고','담당 부서':'운영·기획부',
                            '관련 행사':'원본 행사','event_source_url':url,'notion_id':'a'*32},'event_ids':['EVT-015']}],
            'links':[{'event_id':'EVT-015','document_id':'EDU-SYNTH','evidence_document_id':'OPS-SYNTH','excerpt':'EDU-SYNTH를 준비 자료로 참고합니다.'}],
            'actions':[{'event_id':'EVT-015','source_document_id':'OPS-SYNTH','description':'문서 점검을 진행',
                'source_excerpt':excerpt,'source_assignee':'운영 담당','assigned_role':'operations'}]}
        self.snapshot=Path(self.temp.name)/'snapshot.json'
        self.write()

    def write(self):
        self.snapshot.write_text(json.dumps(self.payload,ensure_ascii=False),encoding='utf-8')

    def run_import(self,**kwargs):
        return call_command('import_event_materials',source=self.snapshot,stdout=StringIO(),**kwargs)

    def test_enriches_only_verified_metadata_and_keeps_accounting_provenance_and_review_on_rerun(self):
        before=self.snapshot.read_bytes()
        self.run_import(operations_assignee='reviewer')
        event=Event.objects.get(pk='EVT-015')
        self.assertEqual(event.title,'원본 행사')
        self.assertEqual(str(event.event_date),'2026-10-24')
        self.assertIsNone(event.as_of)  # 수집일이나 회계 기준일을 운영 원본 기준일로 꾸미지 않는다.
        self.assertEqual(event.source_metadata['accounting_origin']['source_reference'],self.original_event['source_reference'])
        self.assertEqual(Document.objects.get(pk='OPS-SYNTH').document_type,'회고')
        self.assertEqual(Document.objects.filter(events=event).count(),2)
        action=ActionItem.objects.get()
        self.assertEqual(action.assignee,self.user)
        action.review_status='dismissed';action.save()
        self.run_import()  # 옵션 생략은 기존 담당자를 비우지 않는다.
        action.refresh_from_db()
        self.assertEqual((action.review_status,action.assignee_id),('dismissed',self.user.pk))
        self.assertEqual(ActionItem.objects.count(),1)
        self.assertEqual(self.snapshot.read_bytes(),before)
        self.assertEqual(list(FinanceRecord.objects.order_by('pk').values()),self.original_finance)
        # 회계 등록기는 보강된 행사 메타데이터를 지우거나 충돌로 오인하지 않는다.
        call_command('import_accounting',source=self.source,stdout=StringIO())
        self.assertEqual(Event.objects.get(pk='EVT-015').title,'원본 행사')

    def test_dry_run_does_not_enrich_or_create_and_default_does_not_assign_accounts(self):
        self.run_import(dry_run=True)
        self.assertEqual(Event.objects.values().get(pk='EVT-015'),self.original_event)
        self.assertEqual(Document.objects.count(),1)
        self.assertFalse(ActionItem.objects.exists())
        self.run_import()
        self.assertIsNone(ActionItem.objects.get().assignee_id)

    def test_missing_relation_body_id_collision_and_wrong_account_roll_back_everything(self):
        original=deepcopy(self.payload)
        mutations=[lambda p:p['links'][0].update(document_id='MISSING'),
                   lambda p:p['links'][0].update(excerpt='없는 근거'),
                   lambda p:p['documents'][0].update(body=None),
                   lambda p:p['documents'][0]['metadata'].update(event_source_url='https://example.notion.site/other'),
                   lambda p:p['events'].append(deepcopy(p['events'][0])),
                   lambda p:p['actions'][0].update(description='원문에 없는 행동')]
        for mutate in mutations:
            self.payload=deepcopy(original);mutate(self.payload);self.write()
            with self.assertRaises(CommandError): self.run_import()
            self.assertEqual(Event.objects.values().get(pk='EVT-015'),self.original_event)
            self.assertEqual(Document.objects.count(),1)
        self.payload=original;self.write()
        self.user.first_name='다른 사람';self.user.save()
        with self.assertRaises(CommandError): self.run_import(operations_assignee='reviewer')
        self.assertFalse(ActionItem.objects.exists())

    def test_manual_event_and_changed_snapshot_are_never_overwritten(self):
        Event.objects.filter(pk='EVT-015').update(title='수동 행사')
        with self.assertRaises(CommandError): self.run_import()
        self.assertEqual(Event.objects.get(pk='EVT-015').title,'수동 행사')
        Event.objects.filter(pk='EVT-015').update(title='EVT-015')
        self.run_import()
        self.payload['actions'][0]['description']='문서 점검'
        self.write()
        with self.assertRaises(CommandError): self.run_import()
        self.assertEqual(ActionItem.objects.get().description,'문서 점검을 진행')

    def test_metadata_only_document_stays_without_body_and_all_approved_roles_can_read(self):
        self.payload['actions']=[];self.payload['links']=[];self.payload['documents'][0]['body']=None
        self.write();self.run_import()
        doc=Document.objects.get(pk='OPS-SYNTH')
        self.assertIsNone(doc.body)
        for role in ('ceo','education','finance','operations'):
            user=get_user_model().objects.create_user(role)
            Profile.objects.create(user=user,role=role)
            self.client.force_login(user)
            self.assertContains(self.client.get('/events/EVT-015/'),'원본 행사')
            page=self.client.get('/documents/OPS-SYNTH/')
            self.assertContains(page,'본문 없음')
            self.assertContains(page,'회고')

    def test_only_bound_assignee_can_review_and_reading_does_not_grant_write(self):
        self.run_import(operations_assignee='reviewer')
        action=ActionItem.objects.get()
        other=get_user_model().objects.create_user('other')
        Profile.objects.create(user=other,role='ceo')
        self.client.force_login(other)
        self.assertEqual(self.client.patch(f'/api/v1/actions/{action.pk}/',data=json.dumps({'review_status':'confirmed'}),content_type='application/json').status_code,403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.patch(f'/api/v1/actions/{action.pk}/',data=json.dumps({'review_status':'confirmed'}),content_type='application/json').status_code,200)


class CompletionTests(TestCase):
    write=EventMaterialsTests.write
    run_import=EventMaterialsTests.run_import

    def setUp(self):
        EventMaterialsTests.setUp(self)
        self.payload['documents'][0]['body']=None
        self.payload['links']=[];self.payload['actions']=[]
        self.write();self.run_import()
        self.completion=Path(self.temp.name)/'completion.json'
        self.extra={'version':1,'documents':[{'id':'OPS-SYNTH','title':'원본 회고','notion_id':'a'*32,
            'source_url':'https://example.notion.site/'+('a'*32),
            'body':'문서 ID: OPS-SYNTH · 담당: 운영 담당\n\n## 회고\n\n| 항목 | 값 |\n| --- | --- |\n| 상태 | 미기록 |'}],
            'events':[],'links':[]}

    def complete(self,**kwargs):
        self.completion.write_text(json.dumps(self.extra,ensure_ascii=False),encoding='utf-8')
        call_command('complete_event_materials',source=self.completion,stdout=StringIO(),**kwargs)

    def test_fill_rerun_original_import_and_review_preservation(self):
        doc=Document.objects.get(pk='OPS-SYNTH')
        action=ActionItem.objects.create(event_id='EVT-015',source_document=doc,description='기존 검토',
            source_excerpt='기존 근거',assigned_role='operations',assignee=self.user,review_status='dismissed')
        before=list(ActionItem.objects.values())
        self.complete(dry_run=True);doc.refresh_from_db();self.assertIsNone(doc.body)
        self.complete();self.complete();self.run_import()
        doc.refresh_from_db()
        self.assertEqual(doc.body,self.extra['documents'][0]['body'])
        self.assertEqual(doc.source_metadata['문서 유형'],'회고')
        self.assertEqual(list(ActionItem.objects.values()),before)
        self.assertEqual(list(FinanceRecord.objects.order_by('pk').values()),self.original_finance)
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/documents/OPS-SYNTH/'),'<table>')

    def test_wrong_page_missing_target_changed_body_and_duplicates_roll_back(self):
        original=deepcopy(self.extra)
        mutations=[lambda p:p['documents'][0].update(notion_id='b'*32),
            lambda p:p['documents'][0].update(source_url='javascript:alert(1)'),
            lambda p:p['documents'].append(deepcopy(p['documents'][0])),
            lambda p:p.update(links=[{'evidence_document_id':'MISSING','excerpt':'근거'}])]
        for mutate in mutations:
            self.extra=deepcopy(original);mutate(self.extra)
            with self.assertRaises(CommandError): self.complete()
            self.assertIsNone(Document.objects.get(pk='OPS-SYNTH').body)
        self.extra=original;self.complete()
        self.extra['documents'][0]['body']+='변경'
        with self.assertRaises(CommandError): self.complete()
        self.assertNotIn('변경',Document.objects.get(pk='OPS-SYNTH').body)

    def test_only_explicit_event_title_and_target_relation_are_added(self):
        from .models import Event
        event=Event.objects.create(id='EVT-002',title='EVT-002',source_reference='synthetic (관련 일정 ID)')
        FinanceRecord.objects.create(id='SECOND',event=event,source_type='claim',department='education')
        doc=Document.objects.get(pk='EDU-SYNTH');doc.body='실제 행사명(EVT-002) 준비 자료';doc.save()
        self.extra['events']=[{'id':'EVT-002','title':'실제 행사명','evidence_document_id':doc.pk,'excerpt':doc.body}]
        self.complete();self.complete();event.refresh_from_db()
        self.assertEqual(event.title,'실제 행사명')
        self.assertIsNone(event.event_date);self.assertIsNone(event.status)
        self.assertTrue(doc.events.filter(pk=event.pk).exists())
        self.assertEqual(event.source_metadata['accounting_origin']['title'],'EVT-002')
        self.extra['events'][0]['title']='추정 행사'
        with self.assertRaises(CommandError): self.complete()
