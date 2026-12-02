from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand
from core.accounting_sheets import import_sheet_rows


class Command(BaseCommand):
    help = '회계 5개 시트와 예산 반기 요약을 읽기 전용으로 등록합니다. 기존 연결 모델·검토·사용자는 바꾸지 않습니다.'

    def add_arguments(self,parser):
        parser.add_argument('--source',type=Path,default=settings.BASE_DIR/'docs/data/original/회계_데이터_해커톤_참가자용.xlsx')
        parser.add_argument('--dry-run',action='store_true')

    def handle(self,*args,**options):
        created,total = import_sheet_rows(options['source'],dry_run=options['dry_run'])
        self.stdout.write(self.style.SUCCESS(f'시트 원본 {total}행, 신규 {created}행. '+('DB 변경 없음.' if options['dry_run'] else '기존 서비스 데이터 보존.')))
