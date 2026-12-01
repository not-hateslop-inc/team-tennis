import csv
import json
import re
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from core.accounting_import import create_or_verify
from core.models import Department, Document, RecruitmentRecord


def reference(path):
    try:
        return path.resolve().relative_to(settings.BASE_DIR).as_posix()
    except ValueError:
        return path.name


def source_date(value):
    if value is None or value == '':
        return None
    match = re.fullmatch(r'(\d{4})년 (\d{1,2})월 (\d{1,2})일', value)
    if not match:
        raise CommandError('원본 문서 날짜 형식이 다릅니다.')
    return date(*map(int, match.groups()))


def education_rows(root):
    rows = []
    for folder in ('교육·지식 문서', '정기 교육 세션'):
        files = sorted(path for path in root.rglob('*.md') if path.parent.name == folder)
        if not files:
            raise CommandError(f'교육 본문 폴더가 없거나 비어 있습니다: {folder}')
        for path in files:
            body = path.read_text(encoding='utf-8-sig')
            lines = body.splitlines()
            match = re.search(r' ([0-9a-f]{32})\.md$', path.name)
            if not lines or not lines[0].startswith('# ') or not match:
                raise CommandError('교육 본문의 제목 또는 원본 페이지 ID를 확인할 수 없습니다.')
            metadata = {}
            for line in lines[2:]:
                if not line.strip():
                    break
                key, separator, value = line.partition(': ')
                if separator:
                    if key in metadata:
                        raise CommandError('교육 본문 속성이 중복됩니다.')
                    metadata[key] = value
            if metadata.get('담당 부서') != '교육·지식관리부':
                raise CommandError('교육 본문의 담당 부서가 없거나 일치하지 않습니다.')
            identifier = match.group(1)
            if folder == '정기 교육 세션':
                identifier = metadata.get('EDU-ID', '')
                if not re.fullmatch(r'EDU-\d{4}-H[12]-\d+', identifier):
                    raise CommandError('교육 세션의 원본 EDU-ID가 없습니다.')
            rows.append((identifier, {'title': lines[0][2:], 'department': Department.EDUCATION,
                'document_date': source_date(metadata.get('작성일')), 'status': metadata.get('상태'),
                'source_url': None, 'source_reference': reference(path),
                'as_of': source_date(metadata.get('기준일')), 'body': body}))
    if len({identifier for identifier, _ in rows}) != len(rows):
        raise CommandError('교육 문서의 원본 ID가 중복됩니다.')
    return rows


def recruitment_rows(path):
    rows = []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        required = {'지원자 ID', '지원 분야', '담당 부서', 'EVT-ID', '최종 결과'}
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not required <= set(reader.fieldnames):
            raise CommandError('채용 CSV의 필수 열이 없습니다.')
        for number, row in enumerate(reader, 2):
            if not any(row.values()):
                continue
            if None in row or any(value is None for value in row.values()):
                raise CommandError('채용 CSV 행의 열 수가 다릅니다.')
            row = {key: value if value != '' else None for key, value in row.items()}
            identifier = row['지원자 ID']
            if not identifier or row['담당 부서'] != '운영·기획부':
                raise CommandError('채용 ID 또는 담당 부서를 확인할 수 없습니다.')
            rows.append((identifier, {'title': identifier + ' · ' + (row['지원 분야'] or '분야 미기록'),
                'detail': json.dumps(row, ensure_ascii=False, indent=2), 'status': row['최종 결과'],
                'source_reference': f'{reference(path)}#row={number}', 'source_url': None, 'as_of': None}))
    if not rows or len({identifier for identifier, _ in rows}) != len(rows):
        raise CommandError('채용 CSV가 비어 있거나 ID가 중복됩니다.')
    return rows


class Command(BaseCommand):
    help = '로컬에 확보된 교육 Markdown 본문과 채용 CSV만 등록합니다. 행사 관계는 추정하지 않습니다.'

    def add_arguments(self, parser):
        parser.add_argument('--education-root', type=Path, default=settings.BASE_DIR / 'docs/data/notion-export')
        parser.add_argument('--recruitment-source', type=Path, default=settings.BASE_DIR / 'docs/data/original/hateslop_recruitment_60.csv')
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            documents = education_rows(options['education_root'])
            recruitment = recruitment_rows(options['recruitment_source'])
        except (OSError, UnicodeError, ValueError, csv.Error) as exc:
            raise CommandError('로컬 원본 파일을 읽거나 날짜를 검증할 수 없습니다. 변경하지 않았습니다.') from exc
        created = 0
        try:
            for model, rows in ((Document, documents), (RecruitmentRecord, recruitment)):
                for identifier, fields in rows:
                    created += int(create_or_verify(model, identifier, fields))
        except (ValidationError, IntegrityError) as exc:
            raise CommandError('등록 값 또는 ID 검증에 실패해 전체 등록을 취소했습니다.') from exc
        if options['dry_run']:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(f'교육 본문 {len(documents)}건, 채용 {len(recruitment)}건, 신규 {created}건. ' +
            ('DB 변경 없음.' if options['dry_run'] else '원본·사용자·검토 상태를 유지했습니다.')))
