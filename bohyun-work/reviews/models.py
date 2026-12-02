from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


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

    def __str__(self):
        return f'{self.pk} {self.title}'


class EventDocument(models.Model):
    class Relation(models.TextChoices):
        CANDIDATE = 'candidate', '연결 확인 필요'
        VERIFIED = 'verified', '연결 확인됨'

    event = models.ForeignKey(ReviewEvent, on_delete=models.CASCADE)
    document = models.ForeignKey(Document, on_delete=models.PROTECT)
    relation = models.CharField(max_length=16, choices=Relation.choices, default=Relation.CANDIDATE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['event', 'document'], name='unique_review_event_document'),
        ]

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
