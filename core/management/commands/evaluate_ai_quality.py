"""로컬 평가 명세를 읽고 모델/네트워크 없이 검색과 혼합 경로를 비교한다."""
import importlib.util
import json
import time
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import ai_agent
from core.permissions import role_for


class Command(BaseCommand):
    help='원본 없는 로컬 질문 명세로 검색 평가. 모델/DB 쓰기 없음.'

    def add_arguments(self,parser):
        parser.add_argument('username')
        parser.add_argument('--cases',type=Path,default=settings.BASE_DIR/'docs/ai-quality-cases.json')
        parser.add_argument('--baseline',type=Path)
        parser.add_argument('--output',type=Path,required=True)

    def handle(self,*args,**options):
        user=get_user_model().objects.filter(username=options['username']).first()
        if not user or not role_for(user):raise CommandError('승인 계정이 필요합니다.')
        module=ai_agent
        if options['baseline']:
            # 실행 파일은 사용자가 관리하는 로컬 체크아웃 사본으로만 지정한다.
            spec=importlib.util.spec_from_file_location('core._quality_baseline',options['baseline'])
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        cases=json.loads(options['cases'].read_text(encoding='utf-8'))
        checks=[]
        for case in cases:
            started=time.perf_counter()
            with patch.object(module,'call_model',side_effect=module.AgentUnavailable('오프라인 평가')):
                result=module.ask(user,case['question'],case.get('document_id'))
            ids={s['id'] for s in result['sources']}
            expected=set(case.get('expected',[]))
            passed=(any(s['kind']==case['expected_kind'] for s in result['sources']) if 'expected_kind' in case
                    else expected<=ids if expected else not ids)
            checks.append({'case':case['id'],'passed':passed,'required_hits':len(expected&ids),
                'required_count':len(expected),'first_required':bool(result['sources'] and result['sources'][0]['id'] in expected) if expected else None,'sources':[{k:s[k] for k in ('id','kind','sha256')} for s in result['sources']],
                'status':result['status'],'milliseconds':round((time.perf_counter()-started)*1000,2)})
        report={'mode':'offline_retrieval_only','external_calls':0,'model_cost':0,
                'passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks}
        # 이전 시험 결과를 덮어쓰지 않는다.
        with options['output'].open('x',encoding='utf-8') as output:
            json.dump(report,output,ensure_ascii=False,indent=2)
        self.stdout.write(json.dumps({'passed':report['passed'],'total':report['total'],'external_calls':0}))
