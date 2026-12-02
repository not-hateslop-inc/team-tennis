from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Profile, Role


class Command(BaseCommand):
    help = '개인별 로컬 계정 생성. 비밀번호는 숨김 입력하며 기존 계정은 변경하지 않습니다.'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('--role', required=True, choices=Role.values)
        parser.add_argument('--display-name', required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        if User.objects.filter(username=options['username']).exists():
            raise CommandError('이미 있는 계정입니다. 변경하지 않았습니다.')
        user = User(username=options['username'], first_name=options['display_name'])
        try:
            user.full_clean(exclude=['password'])
            password = getpass('새 비밀번호: ')
            if password != getpass('비밀번호 확인: '):
                raise CommandError('비밀번호가 일치하지 않습니다.')
            validate_password(password, user=user)
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from exc
        user.set_password(password)
        user.save()
        Profile.objects.create(user=user, role=options['role'])
        self.stdout.write(self.style.SUCCESS(f'{user.username} 계정을 생성했습니다.'))
