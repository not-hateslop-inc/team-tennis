"""대표 시연 회계 스냅샷의 읽기 전용 등록. 원본 변경·수식 계산·전체 수집은 하지 않는다."""
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
from math import isfinite
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .models import Department, Event, FinanceRecord

EVENT_ID = 'EVT-015'
CLAIM_ID = 'CLM-2026-H2-002'
CUTOFF = date(2026, 11, 26)
DEPARTMENTS = {'교육·지식관리부': Department.EDUCATION, '재무·회계부': Department.FINANCE,
               '운영·기획부': Department.OPERATIONS}
TABLES = {
    '예산': (16, '예산 ID', ['반기', '사용 부서', '편성액']),
    '정산요청': (6, '정산 ID', ['관련 일정 ID', '요청 부서', '요청액', '승인액', '예산 ID', '상태',
                           '연결 거래 ID', '지급일', '지급 예정일', '증빙 참조']),
    '지급예정': (6, '지급예정 ID', ['관련 일정 ID', '요청 부서', '예정액', '승인액', '예산 ID', '상태',
                             '연결 거래 ID', '지급일', '지급 예정일', '증빙 참조']),
    '거래내역': (6, '거래 ID', ['관련 일정 ID', '업무 부서', '금액', '거래일', '입출금 구분', '예산 ID',
                           '원천 유형', '원천 ID', '증빙 참조']),
}


def fail(message):
    raise CommandError(message)


def text(value, label, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        fail(f'{label}: 비어 있거나 올바른 문자열이 아닙니다.')
    return value


def money(value, label):
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not isfinite(value) or int(value) != value or abs(value) > 2**63 - 1):
        fail(f'{label}: 원 단위 정수 또는 미기록만 허용합니다.')
    return int(value)


def day(value, label, required=False):
    if value is None and not required:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    fail(f'{label}: 날짜가 없거나 형식이 다릅니다.')


class SheetRow:
    def __init__(self, sheet, number, cells, cached, headers, filename):
        self.sheet, self.number = sheet, number
        self.cells, self.cached, self.headers = cells, cached, headers
        self.reference = f'{filename}#{sheet}!A{number}'

    def get(self, column, calculated=False):
        index = self.headers[column]
        cell = self.cells[index] if index < len(self.cells) else None
        cached = self.cached[index].value if index < len(self.cached) else None
        if cell is not None and cell.data_type == 'e':
            fail(f'{self.reference} {column}: 원본 셀 오류입니다.')
        if cell is not None and cell.data_type == 'f' and not calculated:
            fail(f'{self.reference} {column}: 직접 값이 필요한 필드에 수식이 있습니다.')
        return cached

    def department(self, column):
        name = self.get(column)
        if name not in DEPARTMENTS:
            fail(f'{self.reference}: 부서가 없거나 지원하지 않는 부서입니다.')
        return DEPARTMENTS[name]


def read_table(raw, cached, filename, sheet, header_row, key, columns, stop_at_blank=False):
    if sheet not in raw.sheetnames:
        fail(f'필수 시트 누락: {sheet}')
    rows = list(raw[sheet].iter_rows())
    values = list(cached[sheet].iter_rows())
    if len(rows) < header_row:
        fail(f'{sheet}: 표 머리글이 없습니다.')
    labels = [cell.value for cell in rows[header_row - 1]]
    for column in [key, *columns]:
        if labels.count(column) != 1:
            fail(f'{sheet}: 필수 열 누락 또는 중복: {column}')
    headers = {column: labels.index(column) for column in [key, *columns]}
    result = {}
    for index in range(header_row, len(rows)):
        if not any(cell.value is not None for cell in rows[index]):
            if stop_at_blank:
                break
            continue
        row = SheetRow(sheet, index + 1, rows[index], values[index], headers, filename)
        identifier = text(row.get(key), f'{row.reference} {key}', required=True)
        if identifier in result:
            fail(f'{sheet}: 원본 ID가 중복됩니다: {identifier}')
        result[identifier] = row
    return result


def require_row(table, identifier, sheet):
    if identifier not in table:
        fail(f'{sheet}: 참조한 원본 ID가 누락되었습니다: {identifier}')
    return table[identifier]


def build_snapshot(path, all_records=False):
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise CommandError('회계 원본 파일을 읽을 수 없습니다. --source 경로를 확인하세요.') from exc
    books = []
    try:
        raw = load_workbook(BytesIO(payload), read_only=True, data_only=False)
        books.append(raw)
        cached = load_workbook(BytesIO(payload), read_only=True, data_only=True)
        books.append(cached)
        tables = {name: read_table(raw, cached, path.name, name, *schema) for name, schema in TABLES.items()}
        summary = read_table(raw, cached, path.name, '예산', 7, '반기', ['기준일'], stop_at_blank=True)
        # 예산 시트는 두 표이므로 반기 요약은 첫 빈 행까지 별도로 읽는다.
        basis = require_row(summary, '2026-H2', '예산 반기 요약')
        as_of = day(basis.get('기준일'), '예산 반기 기준일', required=True)
        if as_of != CUTOFF:
            fail('대표 시연은 2026-11-26 기준 원본만 지원합니다. 다른 기준일은 별도 검토가 필요합니다.')
        target = require_row(tables['정산요청'], CLAIM_ID, '정산요청')
        if target.get('관련 일정 ID') != EVENT_ID:
            fail('대표 정산의 관련 일정 ID가 EVT-015와 일치하지 않습니다.')
        text(target.get('예산 ID'), '대표 정산 예산 ID', required=True)
        events = {}

        def event_for(row, as_of):
            schedule = text(row.get('관련 일정 ID'), row.reference)
            if schedule is None or not schedule.startswith('EVT-'):
                return None
            if not re.fullmatch(r'EVT-\d+', schedule):
                fail(f'{row.reference}: 행사 ID 형식이 다릅니다.')
            events.setdefault(schedule, {'title': schedule, 'event_date': None, 'status': None, 'source_url': None,
                'source_reference': row.reference + ' (관련 일정 ID)', 'as_of': as_of})
            return schedule

        def provenance_for(identifier):
            half = '2026-H2'
            if all_records:
                match = re.fullmatch(r'[A-Z]+-(\d{4}-H[12])-\d+', identifier)
                if not match:
                    fail(f'{identifier}: 반기를 확인할 수 없는 원본 ID입니다.')
                half = match.group(1)
            period = require_row(summary, half, '예산 반기 요약')
            as_of = day(period.get('기준일'), f'{half} 기준일', required=True)
            if as_of > CUTOFF:
                fail('지원 기준일 이후의 회계 스냅샷은 등록하지 않습니다.')
            return as_of, half, {'workbook_sha256': sha256(payload).hexdigest(), 'as_of_reference': period.reference}

        selected = []
        covered_transactions = set()
        for sheet, kind, amount_column, origin_type in (
            ('정산요청', 'claim', '요청액', '정산'), ('지급예정', 'payment', '예정액', '직접 지급'),
        ):
            for identifier, row in tables[sheet].items():
                if not all_records and row.get('관련 일정 ID') != EVENT_ID:
                    continue
                as_of, half, provenance = provenance_for(identifier)
                event_id = event_for(row, as_of)
                department = row.department('요청 부서')
                budget = budget_data(row.get('예산 ID'), department, tables['예산'], half)
                linked = [pair for pair in tables['거래내역'].items()
                          if pair[1].get('원천 ID') == identifier]
                if len(linked) > 1:
                    fail(f'{identifier}: 복수 거래 연결은 지원하지 않습니다. 수동 검토가 필요합니다.')
                txn = None
                if linked:
                    txn_id, txn_row = linked[0]
                    if txn_row.get('원천 유형') != origin_type:
                        fail(f'{identifier}: 거래의 원천 유형이 일치하지 않습니다.')
                    txn = transaction_data(txn_id, txn_row, as_of)
                    if (txn_row.get('관련 일정 ID') != row.get('관련 일정 ID') or txn['department'] != department
                            or txn['budget_id'] != row.get('예산 ID') or txn['direction'] != '출금'):
                        fail(f'{identifier}: 거래의 행사·부서·예산·입출금 관계가 일치하지 않습니다.')
                    covered_transactions.add(txn_id)
                linked_id = text(row.get('연결 거래 ID', calculated=True), f'{identifier} 연결 거래 ID')
                paid_on = day(row.get('지급일', calculated=True), f'{identifier} 지급일')
                if linked_id != (txn['id'] if txn else None) or iso(paid_on) != (txn['transaction_date'] if txn else None):
                    fail(f'{identifier}: 원본 연결 거래/지급일과 거래내역이 다릅니다. 수식 캐시 누락도 확인하세요.')
                status = text(row.get('상태'), f'{identifier} 상태')
                if (status == '지급 완료') != bool(txn):
                    fail(f'{identifier}: 지급 완료 상태와 실제 연결 거래가 일치하지 않습니다.')
                approved = money(row.get('승인액'), f'{identifier} 승인액')
                if txn and approved != txn['amount_krw']:
                    fail(f'{identifier}: 승인액과 연결 거래 금액이 다릅니다. 수동 검토가 필요합니다.')
                details = dict(provenance, source_department=row.get('요청 부서'),
                    approved_amount_krw=approved, scheduled_payment_date=iso(day(row.get('지급 예정일'), f'{identifier} 지급 예정일')),
                    payment_date=iso(paid_on), linked_transaction_id=linked_id,
                    payment_status='paid' if txn else ('unpaid' if status == '승인' else None),
                    evidence_reference=text(row.get('증빙 참조'), f'{identifier} 증빙 참조'), budget=budget, transaction=txn)
                if row.get('관련 일정 ID') is not None and event_id is None:
                    details['schedule_id'] = row.get('관련 일정 ID')
                selected.append((identifier, record_fields(row, kind, department, amount_column, status, as_of, details, event_id)))
        for identifier, row in tables['거래내역'].items():
            if (not all_records and row.get('관련 일정 ID') != EVENT_ID) or identifier in covered_transactions:
                continue
            # 요청을 못 찾은 거래를 독립 거래로 둔갑시키지 않는다.
            if row.get('원천 유형') in ('정산', '직접 지급') or row.get('원천 ID') is not None:
                fail(f'{identifier}: 원천 요청이 누락되었거나 행사 연결이 다릅니다.')
            as_of, half, provenance = provenance_for(identifier)
            event_id = event_for(row, as_of)
            txn = transaction_data(identifier, row, as_of)
            department = txn['department']
            budget = budget_data(row.get('예산 ID'), department, tables['예산'], half)
            details = dict(provenance, source_department=row.get('업무 부서'), approved_amount_krw=None,
                scheduled_payment_date=None, payment_date=None, linked_transaction_id=None, payment_status=None,
                evidence_reference=txn['evidence_reference'], budget=budget, transaction=txn)
            if row.get('관련 일정 ID') is not None and event_id is None:
                details['schedule_id'] = row.get('관련 일정 ID')
            selected.append((identifier, record_fields(row, 'transaction', department, '금액', None, as_of, details, event_id)))
        identifiers = [identifier for identifier, fields in selected]
        if len(identifiers) != len(set(identifiers)):
            fail('서로 다른 표의 원본 ID가 충돌합니다.')
        budgets = {fields['source_details']['budget']['id'] for _, fields in selected
                   if fields['source_details']['budget'] is not None}
        linked_transactions = {fields['source_details']['transaction']['id'] for _, fields in selected
                               if fields['source_type'] != 'transaction' and fields['source_details']['transaction'] is not None}
        if (budgets | linked_transactions) & set(identifiers):
            fail('예산·연결 거래의 원본 ID가 기준 재무 행과 충돌합니다.')
        return events, selected
    except (BadZipFile, InvalidFileException, ParseError, KeyError, ValueError, TypeError, IndexError) as exc:
        raise CommandError('회계 XLSX의 표·값·형식을 읽을 수 없습니다. 원본 구조를 확인하세요.') from exc
    finally:
        for book in books:
            book.close()


def iso(value):
    return value.isoformat() if value is not None else None


def budget_data(identifier, department, table, half='2026-H2'):
    identifier = text(identifier, '예산 ID')
    if identifier is None:
        return None
    row = require_row(table, identifier, '예산')
    if row.department('사용 부서') != department or row.get('반기') != half:
        fail(f'{identifier}: 예산의 부서 또는 반기가 일치하지 않습니다.')
    return {'id': identifier, 'department': department, 'source_department': row.get('사용 부서'),
            'amount_krw': money(row.get('편성액'), f'{identifier} 편성액'), 'source_reference': row.reference}


def transaction_data(identifier, row, as_of):
    occurred = day(row.get('거래일'), f'{identifier} 거래일', required=True)
    if occurred > as_of:
        fail(f'{identifier}: 기준일 이후 실제 거래는 등록하지 않습니다.')
    direction = row.get('입출금 구분')
    if direction not in ('입금', '출금'):
        fail(f'{identifier}: 입출금 구분이 없거나 지원하지 않는 값입니다.')
    return {'id': identifier, 'transaction_date': iso(occurred), 'direction': direction,
            'amount_krw': money(row.get('금액'), f'{identifier} 거래 금액'), 'department': row.department('업무 부서'),
            'budget_id': text(row.get('예산 ID'), f'{identifier} 예산 ID'),
            'origin_type': text(row.get('원천 유형'), f'{identifier} 원천 유형'),
            'origin_id': text(row.get('원천 ID'), f'{identifier} 원천 ID'),
            'evidence_reference': text(row.get('증빙 참조'), f'{identifier} 증빙 참조'), 'source_reference': row.reference}


def record_fields(row, kind, department, amount_column, status, as_of, details, event_id):
    return {'event_id': event_id, 'department': department, 'amount_krw': money(row.get(amount_column), row.reference),
            'status': status, 'as_of': as_of, 'budget_id': text(row.get('예산 ID'), row.reference),
            'source_type': kind, 'source_url': None, 'source_reference': row.reference, 'source_details': details}


def create_or_verify(model, identifier, fields):
    existing = model.objects.filter(pk=identifier).first()
    if existing is not None:
        # 운영 원본으로 보강한 행사에서는 최초 회계 연결 근거를 검증하고 메타데이터를 보존한다.
        if model is Event and existing.source_metadata.get('importer') == 'notion-visible-snapshot/v1':
            original = {name: iso(value) if isinstance(value, (date, datetime)) else value for name,value in fields.items()}
            if existing.source_metadata.get('accounting_origin') == original:
                return False
        different = [name for name, value in fields.items() if getattr(existing, name) != value]
        if different:
            fail(f'{identifier}: 기존 데이터 충돌 ({", ".join(different)}). 덮어쓰지 않았습니다. 별도 DB를 사용하거나 수동 검토하세요.')
        return False
    item = model(pk=identifier, **fields)
    item.full_clean()
    item.save(force_insert=True)
    return True


def import_accounting(path, dry_run=False, all_records=False):
    events, records = build_snapshot(path, all_records=all_records)
    try:
        with transaction.atomic():
            # 가상 자료와 실제 스냅샷은 같은 행사에 섞지 않는다.
            if FinanceRecord.objects.filter(event_id__in=events, source_type='demo_claim').exists():
                fail('EVT-015에 가상 재무 자료가 있습니다. 기존 자료를 보존하고 별도 DB를 사용하세요.')
            evidence_ids = {evidence['id'] for _, fields in records
                            for key in ('budget', 'transaction')
                            if (evidence := fields['source_details'][key]) is not None}
            record_ids = {identifier for identifier, _ in records}
            if FinanceRecord.objects.filter(pk__in=evidence_ids - record_ids).exists():
                fail('예산·거래 근거 ID가 독립 재무 행과 충돌합니다. 중복 집계를 피하기 위해 중단했습니다.')
            created = 0
            for event_id, fields in events.items():
                created += int(create_or_verify(Event, event_id, fields))
            for identifier, fields in records:
                created += int(create_or_verify(FinanceRecord, identifier, fields))
            if dry_run:
                transaction.set_rollback(True)
        return created, len(records)
    except (ValidationError, IntegrityError) as exc:
        raise CommandError('등록 값의 검증 또는 ID 충돌로 전체 등록을 취소했습니다.') from exc
