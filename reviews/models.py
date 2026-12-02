from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .roles import Role


class ReviewEvent(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    title = models.CharField(max_length=255)

    def __str__(self):
        return f'{self.pk} {self.title}'


class Document(models.Model):
    class Department(models.TextChoices):
        OPERATIONS = 'operations', '운영·기획'
        EDUCATION = 'education', '교육·지식관리'

    id = models.CharField(max_length=64, primary_key=True)
    title = models.CharField(max_length=255)
    department = models.CharField(max_length=16, choices=Department.choices)
    document_date = models.DateField(blank=True, null=True)
    session_date = models.DateField(blank=True, null=True)
    status = models.CharField(max_length=100, blank=True, null=True)
    source_url = models.URLField(max_length=500, blank=True, null=True)
    source_as_of = models.DateField(blank=True, null=True)
    summary = models.TextField('열람용 정리', blank=True)
    summary_source = models.CharField('정리 근거', max_length=255, blank=True)

    def __str__(self):
        return f'{self.pk} {self.title}'


class EventDocument(models.Model):
    class Relation(models.TextChoices):
        CANDIDATE = 'candidate', '연결 확인 필요'
        VERIFIED = 'verified', '연결 확인됨'

    event = models.ForeignKey(ReviewEvent, on_delete=models.CASCADE)
    document = models.ForeignKey(Document, on_delete=models.PROTECT)
    relation = models.CharField(max_length=16, choices=Relation.choices, default=Relation.CANDIDATE)
    relation_evidence = models.TextField(
        '행사 연결 근거',
        blank=True,
        help_text='원문의 행사 ID, 관계 필드 또는 행사 레코드에서 문서가 연결된 위치',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['event', 'document'], name='unique_review_event_document'),
        ]

    def clean(self):
        if self.relation == self.Relation.VERIFIED and not (self.relation_evidence or '').strip():
            raise ValidationError({'relation_evidence': '연결 확인의 근거가 되는 원문 위치나 관계 필드를 입력하세요.'})

    def __str__(self):
        return f'{self.event_id} / {self.document}'


class ReviewAction(models.Model):
    class Status(models.TextChoices):
        UNREVIEWED = 'unreviewed', '미검토'
        CONFIRMED = 'confirmed', '확인'
        DISMISSED = 'dismissed', '제외'

    event = models.ForeignKey(ReviewEvent, on_delete=models.CASCADE)
    description = models.TextField()
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True)
    assignee_role = models.CharField('담당 역할', max_length=16, choices=Role.choices, blank=True)
    source_assignee = models.CharField('원문 담당자', max_length=100, blank=True)
    evidence = models.ForeignKey(EventDocument, on_delete=models.PROTECT, blank=True, null=True)
    source_excerpt = models.TextField(blank=True, null=True)
    review_status = models.CharField(max_length=16, choices=Status.choices, default=Status.UNREVIEWED)
    demo_key = models.SlugField(unique=True, blank=True, null=True)

    @property
    def source_document(self):
        if (
            self.evidence_id
            and self.evidence.event_id == self.event_id
            and self.evidence.relation == EventDocument.Relation.VERIFIED
        ):
            return self.evidence.document
        return None

    def clean(self):
        if self.evidence_id and self.source_document is None:
            raise ValidationError({'evidence': '같은 행사와 연결이 확인된 문서만 선택할 수 있습니다.'})
        if self.source_excerpt and self.source_document is None:
            raise ValidationError({'source_excerpt': '근거 문서를 선택하세요.'})

    def __str__(self):
        return self.description


class FinanceRecord(models.Model):
    class Department(models.TextChoices):
        OPERATIONS = 'operations', '운영·기획부'
        EDUCATION = 'education', '교육·지식관리부'
        FINANCE = 'finance', '재무·회계부'

    id = models.CharField(max_length=64, primary_key=True)
    event = models.ForeignKey(ReviewEvent, on_delete=models.PROTECT, related_name='finance_records')
    department = models.CharField(max_length=16, choices=Department.choices)
    amount_krw = models.BigIntegerField(blank=True, null=True)
    status = models.CharField(max_length=100, blank=True, null=True)
    as_of = models.DateField(blank=True, null=True)
    budget_id = models.CharField(max_length=64, blank=True, null=True)
    source_type = models.CharField(max_length=64, blank=True, null=True)
    source_reference = models.TextField(blank=True, null=True)
    is_demo = models.BooleanField(default=False)

    def __str__(self):
        return self.pk


class RecruitingRecord(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    event_id = models.CharField(max_length=64, blank=True, null=True)
    field = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=100, blank=True, null=True)
    as_of = models.DateField(blank=True, null=True)
    source_reference = models.TextField(blank=True, null=True)
    is_demo = models.BooleanField(default=False)

    def __str__(self):
        return self.pk
