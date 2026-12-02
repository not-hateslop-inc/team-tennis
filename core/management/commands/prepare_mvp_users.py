from getpass import getpass
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Profile, Role

ACCOUNTS = [('noh', '노헤슬', Role.CEO), ('kim', '김헤슬', Role.EDUCATION),
            ('lee', '이헤슬', Role.FINANCE), ('park', '박헤슬', Role.OPERATIONS)]


class Command(BaseCommand):
    help = '로컬 MVP의 지정된 네 계정만 생성/재설정합니다. 비밀번호는 숨김 입력합니다.'

    def add_arguments(self, parser):
        parser.add_argument('--allow-weak-password', action='store_true',
            help='로컬 시연에 한해 이 네 계정의 비밀번호 정책 검사를 생략합니다. 일반 회원가입에는 영향이 없습니다.')

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG or settings.DATABASES['default']['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('DEBUG=True인 로컬 SQLite 시연에서만 사용할 수 있습니다.')
        self.stdout.write(f'대상 DB: {Path(settings.DATABASES["default"]["NAME"]).resolve()}')
        password = getpass('네 계정의 시연 비밀번호: ')
        if not password or password != getpass('비밀번호 확인: '):
            raise CommandError('비밀번호가 비어 있거나 일치하지 않습니다.')
        User = get_user_model()
        for username, name, role in ACCOUNTS:
            if User.objects.filter(username__iexact=username).exclude(username=username).exists():
                raise CommandError('대소문자만 다른 시연 계정이 있습니다. 수동 확인 후 다시 실행하세요.')
            user, _ = User.objects.get_or_create(username=username)
            user.first_name = name
            user.is_active = True
            user.is_staff = False
            user.is_superuser = False
            if not options['allow_weak_password']:
                try:
                    validate_password(password, user=user)
                except ValidationError as exc:
                    raise CommandError('; '.join(exc.messages)) from exc
            user.set_password(password)
            user.full_clean()
            user.save()
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = role
            profile.requested_department = None if role == Role.CEO else role
            profile.full_clean()
            profile.save(update_fields=['role', 'requested_department'])
        self.stdout.write(self.style.SUCCESS('noh / kim / lee / park 계정을 준비했습니다. 다른 사용자와 서비스 자료는 유지했습니다.'))
