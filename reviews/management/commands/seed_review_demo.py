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
        'summary_source': '교육·지식 문서 목록의 2026-11-10 회의록 항목',
        'summary': (
            '2026년 하반기 미니 해커톤의 운영 준비를 다룬 회의록입니다. '
            '교육·지식 문서 목록에는 회의록으로 분류되어 있으며, 주제는 운영과 평가·LLMOps입니다.\n\n'
            '이 정리는 문서 목록에 근거합니다. 회의의 세부 안건과 결정 사항은 원문 확인이 필요합니다.'
        ),
    },
    {
        'id': 'EDU-2026-H2-11',
        'title': 'LLM Agent 미니 해커톤',
        'session_date': date(2026, 11, 19),
        'status': '완료',
        'source_url': 'https://www.notion.so/010f2e9d5ebf83a7864681dd7cca548c',
        'summary_source': '정기 교육 세션 목록의 EDU-2026-H2-11 항목',
        'summary': (
            'LLM Agent를 주제로 한 2026년 하반기 심화 교육 세션입니다. '
            '정기 교육 세션 목록에는 11월 19일에 진행된 완료 세션으로 기록되어 있습니다. '
            '목록에 기록된 주제는 Agent와 평가·LLMOps입니다.\n\n'
            '이 정리는 교육 세션 목록에 근거합니다. 실습 자료와 결과는 원문 확인이 필요합니다.'
        ),
    },
]
DEMO_ACTIONS = {
    'evt-015-presentation-materials': '발표 자료 확인',
    'evt-015-environment-check': '환경 점검',
}


class Command(BaseCommand):
    help = 'EVT-015의 교육 자료 후보와 기능 시연용 확인 사항을 준비합니다.'

    def add_arguments(self, parser):
        parser.add_argument('--assignee', help='발표 자료 확인에 배정할 기존 운영 계정')
        parser.add_argument('--education-assignee', help='환경 점검에 배정할 기존 교육 계정')

    @transaction.atomic
    def handle(self, *args, **options):
        event, _ = ReviewEvent.objects.get_or_create(
            id=DEMO_EVENT_ID,
            defaults={'title': '2026 하반기 사내 해커톤'},
        )

        for candidate in EDUCATION_CANDIDATES:
            metadata = {**candidate, 'department': Document.Department.EDUCATION}
            document_id = metadata.pop('id')
            document, created = Document.objects.get_or_create(id=document_id, defaults=metadata)
            if not created:
                matching_department = Document.objects.filter(pk=document_id, department=metadata['department'])
                matching_department.filter(summary='', summary_source='').update(
                    summary=metadata['summary'], summary_source=metadata['summary_source'],
                )
                matching_department.filter(summary=metadata['summary'], summary_source='').update(
                    summary_source=metadata['summary_source'],
                )
            EventDocument.objects.get_or_create(event=event, document=document)

        for key, description in DEMO_ACTIONS.items():
            option = 'education_assignee' if key == 'evt-015-environment-check' else 'assignee'
            assignee = self.get_assignee(options[option])
            action, _ = ReviewAction.objects.get_or_create(
                demo_key=key,
                defaults={'event': event, 'description': description},
            )
            if assignee:
                ReviewAction.objects.filter(
                    pk=action.pk, assignee__isnull=True,
                ).update(assignee=assignee)

        self.stdout.write(self.style.SUCCESS(f'{event.pk} 시연 자료를 준비했습니다.'))

    def get_assignee(self, username):
        if not username:
            return None
        users = get_user_model()._default_manager
        try:
            user = users.get_by_natural_key(username)
        except users.model.DoesNotExist as error:
            raise CommandError('해당 사용자를 먼저 생성하세요.') from error
        if not user.is_active:
            raise CommandError('활성 계정을 지정하세요.')
        return user
