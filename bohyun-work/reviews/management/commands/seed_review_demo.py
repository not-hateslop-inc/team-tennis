from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reviews.demo_urls import DEMO_EVENT_ID
from reviews.models import Document, EventDocument, ReviewAction, ReviewEvent


EDUCATION_CANDIDATES = [
    {
        'id': 'dd9f2e9d5ebf830abd9501bed4b45403',
        'title': '회의록 2026-11-10 하반기 미니 해커톤 운영 준비',
        'document_date': date(2026, 11, 10),
        'source_url': 'https://www.notion.so/dd9f2e9d5ebf830abd9501bed4b45403',
    },
    {
        'id': 'EDU-2026-H2-11',
        'title': 'LLM Agent 미니 해커톤',
        'session_date': date(2026, 11, 19),
        'status': '완료',
        'source_url': 'https://www.notion.so/010f2e9d5ebf83a7864681dd7cca548c',
    },
]
DEMO_ACTIONS = {
    'evt-015-presentation-materials': '발표 자료 확인',
    'evt-015-environment-check': '환경 점검',
}


class Command(BaseCommand):
    help = 'EVT-015의 교육 자료 후보와 기능 시연용 확인 사항을 준비합니다.'

    def add_arguments(self, parser):
        parser.add_argument('--assignee', help='시연 항목에 배정할 기존 사용자 계정')

    @transaction.atomic
    def handle(self, *args, **options):
        assignee = None
        if options['assignee']:
            users = get_user_model()._default_manager
            try:
                assignee = users.get_by_natural_key(options['assignee'])
            except users.model.DoesNotExist as error:
                raise CommandError('해당 사용자를 먼저 생성하세요.') from error
            if not assignee.is_active:
                raise CommandError('활성 계정을 지정하세요.')

        event, _ = ReviewEvent.objects.get_or_create(
            id=DEMO_EVENT_ID,
            defaults={'title': '2026 하반기 사내 해커톤'},
        )

        for candidate in EDUCATION_CANDIDATES:
            metadata = {**candidate, 'department': Document.Department.EDUCATION}
            document_id = metadata.pop('id')
            document, _ = Document.objects.get_or_create(id=document_id, defaults=metadata)
            EventDocument.objects.get_or_create(event=event, document=document)

        for key, description in DEMO_ACTIONS.items():
            action, _ = ReviewAction.objects.get_or_create(
                demo_key=key,
                defaults={'event': event, 'description': description, 'assignee': assignee},
            )
            if assignee:
                ReviewAction.objects.filter(
                    pk=action.pk, assignee__isnull=True, review_status=ReviewAction.Status.UNREVIEWED,
                ).update(assignee=assignee)

        self.stdout.write(self.style.SUCCESS(f'{event.pk} 시연 자료를 준비했습니다.'))
