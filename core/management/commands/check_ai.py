"""키 값·질문·본문을 출력하지 않는 로컬 준비 상태/계정 모델 접근 검사."""
import importlib.util
import http.client
import json
import os

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'AI 준비 상태 확인. --check-api는 문서를 보내지 않고 설정 모델 접근만 확인합니다.'

    def add_arguments(self, parser):
        parser.add_argument('--check-api', action='store_true')

    def handle(self, *args, **options):
        key = os.environ.get('OPENAI_API_KEY', '').strip()
        model = os.environ.get('OPENAI_MODEL', 'gpt-6-luna')
        self.stdout.write(json.dumps({'key_configured': bool(key), 'model': model,
            'external_data_approved': os.environ.get('AI_EXTERNAL_DATA_APPROVED') == '1',
            'graphrag_installed': importlib.util.find_spec('graphrag') is not None}, ensure_ascii=False))
        if not options['check_api']:
            return
        if not key:
            raise CommandError('API 키가 없습니다. 로컬 .env에 설정하세요. 키 값을 채팅에 보내지 마세요.')
        # 고정 URL만 요청하고 응답/예외 본문을 출력하지 않는다. 문서 전송·생성 과금 없음.
        connection = http.client.HTTPSConnection('api.openai.com', timeout=15)
        try:
            connection.request('GET', '/v1/models', headers={'Authorization': f'Bearer {key}'})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError
            data = json.loads(response.read(1000000))
            available = model in {item['id'] for item in data['data']}
        except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
            raise CommandError('API 모델 접근 확인에 실패했습니다. 키·권한·네트워크를 확인하세요.') from None
        finally:
            connection.close()
        if not available:
            raise CommandError('설정 모델이 계정 모델 목록에 없습니다. OPENAI_MODEL을 확인하세요.')
        self.stdout.write('설정 모델이 계정 모델 목록에 있습니다. 실제 생성·쿼터는 소규모 질문으로 확인하세요.')
