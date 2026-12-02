"""기존 연결 모델과 분리된 원본 5개 시트 읽기용 스냅샷. 합계·승인·지급을 수행하지 않는다."""
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import re
from zipfile import BadZipFile

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from openpyxl import load_workbook

from .accounting_import import CUTOFF, build_snapshot, day, money, read_table, text, import_accounting
from .models import AccountingRow

# 시트, 표 머리글 행, 원본 식별 열, 제목/부서/분류/일자/금액/상태 열
SCHEMAS = {
    'budget': ('예산',16,'예산 ID','지출 항목','사용 부서','지출 항목','승인일','편성액',None),
    'transaction': ('거래내역',6,'거래 ID','거래 내역','업무 부서','분류','거래일','금액',None),
    'claim': ('정산요청',6,'정산 ID','사용 목적','요청 부서','지출 항목','사용일','요청액','상태'),
    'payment': ('지급예정',6,'지급예정 ID','지급 목적','요청 부서','지출 항목','지급 예정일','예정액','상태'),
    'policy': ('권한기준',6,'규칙 ID','처리 기준',None,'규칙 유형','적용 시작일',None,None),
}


def json_value(value):
    if isinstance(value, (date,datetime)):
        return value.date().isoformat() if isinstance(value,datetime) else value.isoformat()
    if isinstance(value,float) and value.is_integer():
        return int(value)
    if value is None or isinstance(value,(str,int,float,bool)):
        return value
    raise CommandError('지원하지 않는 원본 셀 값입니다.')


def row_payload(row):
    values, formulas = {}, {}
    for label,index in row.headers.items():
        cell = row.cells[index] if index < len(row.cells) else None
        if index < len(row.cached) and row.cached[index].data_type == 'e':
            raise CommandError(f'{row.reference}: 저장된 계산 결과에 오류가 있습니다.')
        values[label] = json_value(row.get(label, calculated=True))
        if cell is not None and cell.data_type == 'f':
            formulas[label] = cell.value if isinstance(cell.value,str) else cell.value.text
    return values, formulas


def build_sheet_rows(path):
    # 기존 등록기의 관계/부서/금액/기준일 검증도 동일하게 적용한다. DB에 쓰지는 않는다.
    _, canonical = build_snapshot(path, all_records=True)
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise CommandError('원본 회계 파일을 읽을 수 없습니다.') from exc
    digest = sha256(payload).hexdigest()
    if any(fields['source_details']['workbook_sha256'] != digest for _,fields in canonical):
        raise CommandError('검증 중 원본 파일이 바뀌었습니다. 다시 실행하세요.')
    raw = cached = None
    try:
        raw = load_workbook(BytesIO(payload),read_only=True,data_only=False)
        cached = load_workbook(BytesIO(payload),read_only=True,data_only=True)
        summary = read_table(raw,cached,path.name,'예산',7,'반기',['기준일','기초 잔액','예상 수입','실제 수입','실제 지출','잔액','승인된 미지급액','지급 반영 잔액','검토 전 요청액'],stop_at_blank=True)
        periods = {key:day(row.get('기준일'),f'{key} 기준일',required=True) for key,row in summary.items()}
        if any(value > CUTOFF for value in periods.values()):
            raise CommandError('지원 기준일 이후의 요약이 있습니다.')
        output = []
        for sheet,schema in SCHEMAS.items():
            name,header,key,title_column,dept_column,category_column,date_column,amount_column,status_column = schema
            header_cells = list(raw[name].iter_rows())[header-1]
            columns = [cell.value for cell in header_cells if cell.value is not None and cell.value != key]
            if sheet == 'policy' and not {'규칙 유형','적용 대상자','대상 데이터','부서 범위','허용 작업','적용 조건','처리 기준','우선순위','적용 시작일','적용 종료일','비고'}.issubset(columns):
                raise CommandError('권한기준: 필수 열이 누락되었습니다.')
            for label in (title_column,dept_column,category_column,date_column,amount_column,status_column):
                if label and label not in columns:
                    raise CommandError(f'{name}: 필수 열 누락: {label}')
            rows = read_table(raw,cached,path.name,name,header,key,columns)
            if not rows:
                raise CommandError(f'{name}: 원본 행이 없습니다. 자료 누락 여부를 확인하세요.')
            for identifier,row in rows.items():
                values,formulas = row_payload(row)
                department = row.department(dept_column) if dept_column else None
                basis = None
                if sheet != 'policy':
                    match = re.fullmatch(r'[A-Z]+-(\d{4}-H[12])-\d+',identifier)
                    if not match or match.group(1) not in periods:
                        raise CommandError('원본 행의 반기 기준일을 확인할 수 없습니다.')
                    basis = periods[match.group(1)]
                output.append({'sheet':sheet,'section':'detail','source_key':identifier,'original_id':identifier,
                    'title':text(row.get(title_column),row.reference),'department':department,
                    'category':text(row.get(category_column),row.reference),
                    'record_date':day(row.get(date_column),row.reference),
                    'amount_krw':money(row.get(amount_column),row.reference) if amount_column else None,
                    'status':text(row.get(status_column),row.reference) if status_column else None,
                    'as_of':basis,'source_reference':row.reference,'source_url':None,
                    'data':values,'formulas':formulas,'workbook_sha256':digest})
        for period,row in summary.items():
            values,formulas = row_payload(row)
            output.append({'sheet':'budget','section':'summary','source_key':period,'original_id':None,
                'title':period,'department':None,'category':None,'record_date':None,'amount_krw':None,'status':None,
                'as_of':periods[period],'source_reference':row.reference,'source_url':None,
                'data':values,'formulas':formulas,'workbook_sha256':digest})
        return output
    except (KeyError,IndexError,TypeError,ValueError,BadZipFile) as exc:
        raise CommandError('5개 시트의 표 구조·값을 읽을 수 없습니다.') from exc
    finally:
        if raw: raw.close()
        if cached: cached.close()


def import_sheet_rows(path,dry_run=False):
    # 기존 통합 모델의 가상 자료/동일 ID/근거 ID 충돌도 무변경 검증한다.
    import_accounting(path,dry_run=True,all_records=True)
    rows = build_sheet_rows(path)
    try:
        with transaction.atomic():
            created = 0
            for fields in rows:
                item = AccountingRow.objects.filter(sheet=fields['sheet'],source_key=fields['source_key']).first()
                if item:
                    if any(getattr(item,key)!=value for key,value in fields.items()):
                        raise CommandError('기존 시트 스냅샷과 값·출처가 충돌합니다. 전체 등록을 취소했습니다.')
                else:
                    item = AccountingRow(**fields)
                    item.full_clean()
                    item.save(force_insert=True)
                    created += 1
            if dry_run: transaction.set_rollback(True)
        return created,len(rows)
    except (ValidationError,IntegrityError) as exc:
        raise CommandError('시트 행 검증 또는 ID 충돌로 전체 등록을 취소했습니다.') from exc
