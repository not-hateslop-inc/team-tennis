from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Profile, Role


class Command(BaseCommand):
    help = '신뢰된 로컬 운영자가 미승인 계정의 역할을 승인합니다. 기존의 다른 승인 역할은 변경하지 않습니다.'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('--role', required=True, choices=Role.values)

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            profile = Profile.objects.select_for_update().select_related('user').get(user__username=options['username'])
        except Profile.DoesNotExist as exc:
            raise CommandError('가입 프로필이 있는 계정을 찾을 수 없습니다.') from exc
        if not profile.user.is_active:
            raise CommandError('비활성 계정은 승인할 수 없습니다.')
        if profile.role is not None and profile.role != options['role']:
            raise CommandError('이미 다른 역할로 승인된 계정입니다. 기존 역할을 변경하지 않았습니다.')
        profile.role = options['role']
        profile.full_clean()
        profile.save(update_fields=['role'])
        self.stdout.write(self.style.SUCCESS(f'{profile.user.username}: {profile.get_role_display()} 역할을 승인했습니다.'))
