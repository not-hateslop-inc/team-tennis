from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import ActionItem, Department, Document, Event, FinanceRecord

SOURCE = 'seed_demo: 자체 작성 가상 시연 데이터. 원본 자료를 확인하거나 가져온 결과가 아님.'


class Command(BaseCommand):
    help = '원본 자료 없이 가상 EVT-015 시연 데이터를 생성합니다. 기존 자료는 덮어쓰지 않습니다.'

    @transaction.atomic
    def handle(self, *args, **options):
        if Event.objects.filter(pk='EVT-015').exclude(source_reference=SOURCE).exists():
            raise CommandError('EVT-015가 이미 다른 출처로 존재합니다. 덮어쓰지 않았습니다.')
        for model, ids in ((Document, ['DEMO-DOC-OPS']), (FinanceRecord, ['DEMO-CLM-OPS', 'DEMO-CLM-EDU', 'DEMO-CLM-FIN'])):
            if model.objects.filter(pk__in=ids).exclude(source_reference=SOURCE).exists():
                raise CommandError('시연 ID가 다른 출처와 충돌합니다. 변경하지 않았습니다.')
        common = {'as_of': date(2026, 11, 26), 'source_reference': SOURCE}
        event, _ = Event.objects.get_or_create(pk='EVT-015', defaults={
            'title': '[가상 시연] 2026 하반기 사내 해커톤', 'status': '행사 완료(가상)', **common,
        })
        document, _ = Document.objects.get_or_create(pk='DEMO-DOC-OPS', defaults={
            'title': '[가상 시연] 운영 점검 예시', 'department': Department.OPERATIONS, 'status': '초안(가상)', **common,
        })
        document.events.add(event)
        for suffix, department, amount, status in (
            ('OPS', Department.OPERATIONS, 48000, '승인·미지급'),
            ('EDU', Department.EDUCATION, None, None),
            ('FIN', Department.FINANCE, 0, '지급 완료'),
        ):
            FinanceRecord.objects.get_or_create(pk=f'DEMO-CLM-{suffix}', defaults={
                'event': event, 'department': department, 'amount_krw': amount, 'status': status,
                'source_type': 'demo_claim', **common,
            })
        ActionItem.objects.get_or_create(event=event, source_document=document,
            description='[가상 시연] 발표 환경 확인 필요 (담당자 미지정)',
            defaults={'source_excerpt': '자체 작성 예시. 실제 원문 인용 아님.'})
        self.stdout.write(self.style.SUCCESS('가상 시연 데이터를 준비했습니다. 사용자·기존 검토 상태는 변경하지 않았습니다.'))
