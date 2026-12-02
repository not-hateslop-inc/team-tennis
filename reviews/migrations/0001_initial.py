import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Document',
            fields=[
                ('id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=255)),
                ('department', models.CharField(choices=[('operations', '운영·기획'), ('education', '교육·지식관리')], max_length=16)),
                ('document_date', models.DateField(blank=True, null=True)),
                ('session_date', models.DateField(blank=True, null=True)),
                ('status', models.CharField(blank=True, max_length=100, null=True)),
                ('source_url', models.URLField(blank=True, max_length=500, null=True)),
                ('source_as_of', models.DateField(blank=True, null=True)),
            ],
        ),
        migrations.CreateModel(
            name='ReviewEvent',
            fields=[
                ('id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=255)),
            ],
        ),
        migrations.CreateModel(
            name='EventDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('relation', models.CharField(choices=[('candidate', '연결 확인 필요'), ('verified', '연결 확인됨')], default='candidate', max_length=16)),
                ('document', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='reviews.document')),
                ('event', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='reviews.reviewevent')),
            ],
        ),
        migrations.CreateModel(
            name='ReviewAction',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('description', models.TextField()),
                ('source_excerpt', models.TextField(blank=True, null=True)),
                ('review_status', models.CharField(choices=[('unreviewed', '미검토'), ('confirmed', '확인'), ('dismissed', '제외')], default='unreviewed', max_length=16)),
                ('demo_key', models.SlugField(blank=True, null=True, unique=True)),
                ('assignee', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ('evidence', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='reviews.eventdocument')),
                ('event', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='reviews.reviewevent')),
            ],
        ),
        migrations.AddConstraint(
            model_name='eventdocument',
            constraint=models.UniqueConstraint(fields=('event', 'document'), name='unique_review_event_document'),
        ),
    ]
