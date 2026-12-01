from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.accounting_import import import_accounting


class Command(BaseCommand):
    help = '회계 XLSX에서 EVT-015의 확인된 정산·지급·거래 근거를 등록합니다. 원본·기존 데이터는 수정하지 않습니다.'

    def add_arguments(self, parser):
        parser.add_argument('--source', type=Path,
            default=settings.BASE_DIR / 'docs/data/original/회계_데이터_해커톤_참가자용.xlsx')
        parser.add_argument('--dry-run', action='store_true', help='실제 등록과 충돌 검사를 수행한 뒤 DB 변경을 되돌립니다.')

    def handle(self, *args, **options):
        created, records = import_accounting(options['source'], dry_run=options['dry_run'])
        mode = '검증 완료 (DB 변경 없음)' if options['dry_run'] else '등록 완료'
        self.stdout.write(self.style.SUCCESS(f'{mode}: 행사 EVT-015, 재무 {records}건, 신규 객체 {created}건. 기준일 2026-11-26.'))
