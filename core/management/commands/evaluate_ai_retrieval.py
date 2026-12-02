"""외부 호출 없이 작은 질문 집합의 검색·출처 재현성을 검사한다. DB를 쓰지 않는다."""
import json
import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.ai_agent import finance_answer, retrieve, source
from core.permissions import role_for


class Command(BaseCommand):
    help = '승인 사용자 기준 실제 로컬 자료의 AI 검색을 평가합니다. 외부 호출/DB 변경 없음.'

    def add_arguments(self, parser):
        parser.add_argument('username')

    def handle(self, *args, **options):
        user = get_user_model().objects.filter(username=options['username']).first()
        if user is None or not role_for(user):
            raise CommandError('승인된 로컬 계정이 필요합니다.')
        tests = [
            ('EVT-011 워크숍 사고와 운영 교육 후속 조치', {'bb6f2e9d5ebf83948a508129e4bb0921', '6f2f2e9d5ebf8314a3e48145e6f4f3b3'}),
            ('2026 상반기 교육 회고 요약', {'bb6f2e9d5ebf83948a508129e4bb0921'}),
            ('OPS-027 회고 요약', set()),
        ]
        results = []
        for question, expected in tests:
            started = time.perf_counter()
            docs, relations, warnings = retrieve(user, question)
            actual = {str(doc.pk) for doc in docs}
            results.append({'question': question, 'passed': expected <= actual if expected else not actual,
                'milliseconds': round((time.perf_counter() - started) * 1000, 2),
                'sources': [{key: value for key, value in source(doc, 'document', doc.body or '').items()
                             if key not in {'text', 'title'}} for doc in docs],
                'relationship_count': len(relations), 'warnings': warnings})
        finance = finance_answer(user, 'CLM-2026-H2-002 금액')
        facts = finance['facts']
        results.append({'case': 'finance', 'passed': len(facts) == 1 and facts[0]['amount_krw'] == 48000
                        and facts[0]['payment_status'] == 'unpaid' and str(facts[0]['as_of']) == '2026-11-26'})
        self.stdout.write(json.dumps({'external_calls': 0, 'retrieval': 'sqlite_explicit_links',
                                    'checks': results}, ensure_ascii=True, default=str, indent=2))
        if not all(result['passed'] for result in results):
            raise CommandError('검색 기대값과 다릅니다. 원본 확보/등록 상태를 확인하세요. 생성 품질 평가는 별도입니다.')
