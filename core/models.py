from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Department(models.TextChoices):
    EDUCATION = 'education', '교육'
    FINANCE = 'finance', '재무'
    OPERATIONS = 'operations', '운영'


class Role(models.TextChoices):
    CEO = 'ceo', 'CEO'
    EDUCATION = 'education', '교육'
    FINANCE = 'finance', '재무'
    OPERATIONS = 'operations', '운영'


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    # 가입자가 입력한 부서는 권한이 아니다. role은 신뢰된 로컬 승인으로만 부여한다.
    requested_department = models.CharField(max_length=16, choices=Department.choices, null=True, blank=True)
    role = models.CharField(max_length=16, choices=Role.choices, null=True, blank=True, default=None)


class SourceRecord(models.Model):
    # 원본 스냅샷. 서비스 검토는 ActionItem에만 기록한다.
    status = models.CharField(max_length=200, null=True, blank=True)
    source_url = models.URLField(null=True, blank=True)
    source_reference = models.TextField(null=True, blank=True)
    as_of = models.DateField(null=True, blank=True)

    class Meta:
        abstract = True


class Event(SourceRecord):
    id = models.CharField(primary_key=True, max_length=100)
    title = models.CharField(max_length=300)
    event_date = models.DateField(null=True, blank=True)
    source_metadata = models.JSONField(default=dict, blank=True)

    @property
    def has_confirmed_title(self):
        title = self.title.strip()
        return bool(title and title != self.pk)


class Document(SourceRecord):
    id = models.CharField(primary_key=True, max_length=100)
    title = models.CharField(max_length=300)
    department = models.CharField(max_length=16, choices=Department.choices)
    document_date = models.DateField(null=True, blank=True)
    body = models.TextField(null=True, blank=True)
    source_metadata = models.JSONField(default=dict, blank=True)

    @property
    def human_id(self):
        from .document_reading import human_id
        return human_id(self)
    @property
    def document_type(self):
        from .document_reading import split_export
        value = (self.source_metadata.get('문서 유형') or split_export(self)[0].get('문서 유형', '')).strip()
        if value:
            return value
        # 내보내기의 원본 컬렉션 경로를 근거로 세션을 구분한다.
        if '/정기 교육 세션/' in (self.source_reference or '').replace('\\', '/'):
            return '정기 교육 세션'
        return '미기록'

    # 확인된 연결만 등록. 관계가 미확정이면 비워 둔다.
    events = models.ManyToManyField(Event, related_name='documents', blank=True)


class FinanceRecord(SourceRecord):
    id = models.CharField(primary_key=True, max_length=100)
    event = models.ForeignKey(Event, null=True, blank=True, on_delete=models.PROTECT, related_name='finance_records')
    department = models.CharField(max_length=16, choices=Department.choices)
    amount_krw = models.BigIntegerField(null=True, blank=True)
    budget_id = models.CharField(max_length=100, null=True, blank=True)
    source_type = models.CharField(max_length=100)
    # 정산/지급의 예산·거래 근거. 별도 금액 행을 만들지 않아 중복 집계를 피한다.
    source_details = models.JSONField(default=dict, blank=True)

    @property
    def kind_label(self):
        return {'claim': '정산 요청', 'payment': '지급 요청', 'transaction': '독립 거래', 'demo_claim': '가상 시연'}.get(self.source_type, self.source_type)

    @property
    def payment_label(self):
        return {'paid': '지급 완료', 'unpaid': '승인 후 미지급'}.get(self.source_details.get('payment_status'), '미확인')


class ActionItem(models.Model):
    class ReviewStatus(models.TextChoices):
        UNREVIEWED = 'unreviewed', '미검토'
        CONFIRMED = 'confirmed', '검토 확인'
        DISMISSED = 'dismissed', '제외'

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name='actions')
    description = models.TextField()
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    assigned_role = models.CharField(max_length=16, choices=Role.choices, null=True, blank=True)
    source_document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.PROTECT)
    source_excerpt = models.TextField(null=True, blank=True)
    review_status = models.CharField(max_length=16, choices=ReviewStatus.choices, default=ReviewStatus.UNREVIEWED)

    def clean(self):
        if self.source_document_id and self.event_id and not self.source_document.events.filter(pk=self.event_id).exists():
            raise ValidationError('근거 문서는 확인된 행사 연결이 있어야 합니다.')


class RecruitmentRecord(SourceRecord):
    id = models.CharField(primary_key=True, max_length=100)
    title = models.CharField(max_length=300)
    detail = models.TextField()


class AccountingRow(SourceRecord):
    class Sheet(models.TextChoices):
        BUDGET = 'budget', '예산'
        TRANSACTION = 'transaction', '거래내역'
        CLAIM = 'claim', '정산요청'
        PAYMENT = 'payment', '지급예정'
        POLICY = 'policy', '권한기준'

    sheet = models.CharField(max_length=16, choices=Sheet.choices)
    section = models.CharField(max_length=16, default='detail', choices=[('detail','상세'),('summary','반기 요약')])
    source_key = models.CharField(max_length=100)
    original_id = models.CharField(max_length=100, null=True, blank=True)
    title = models.CharField(max_length=500, null=True, blank=True)
    department = models.CharField(max_length=16, choices=Department.choices, null=True, blank=True)
    category = models.CharField(max_length=200, null=True, blank=True)
    record_date = models.DateField(null=True, blank=True)
    amount_krw = models.BigIntegerField(null=True, blank=True)
    data = models.JSONField(default=dict)
    formulas = models.JSONField(default=dict, blank=True)
    workbook_sha256 = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['sheet','source_key'], name='unique_accounting_source_key')]

    @property
    def department_label(self):
        return self.get_department_display() if self.department else self.data.get('부서 범위')

    @property
    def date_label(self):
        return {'budget':'승인일','transaction':'거래일','claim':'사용일','payment':'실제 지급일','policy':'적용 시작일'}.get(self.sheet,'원본 일자')

    @property
    def display_amount(self):
        return self.data.get('실제 지출') if self.section == 'summary' else self.amount_krw

    @property
    def payment_label(self):
        if self.sheet not in ('claim','payment'):
            return ''
        linked = self.data.get('연결 거래 ID')
        paid_on = self.data.get('지급일')
        if self.status == '지급 완료' and linked and paid_on:
            return '지급 완료'
        if self.status == '승인' and linked is None and paid_on is None:
            return '승인 후 미지급'
        return '지급 미확인'
