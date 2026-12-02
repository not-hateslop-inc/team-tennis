from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('reviews', '0002_document_summary'),
    ]

    operations = [
        migrations.AddField(
            model_name='document',
            name='summary_source',
            field=models.CharField(blank=True, max_length=255, verbose_name='정리 근거'),
        ),
        migrations.AddField(
            model_name='eventdocument',
            name='relation_evidence',
            field=models.TextField(
                blank=True,
                help_text='원문의 행사 ID, 관계 필드 또는 행사 레코드에서 문서가 연결된 위치',
                verbose_name='행사 연결 근거',
            ),
        ),
    ]
