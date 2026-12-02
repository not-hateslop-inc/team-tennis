import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('reviews', '0004_reviewaction_source_assignee'),
    ]

    operations = [
        migrations.CreateModel(
            name='FinanceRecord',
            fields=[
                ('id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                (
                    'department',
                    models.CharField(
                        choices=[
                            ('operations', '운영·기획부'),
                            ('education', '교육·지식관리부'),
                            ('finance', '재무·회계부'),
                        ],
                        max_length=16,
                    ),
                ),
                ('amount_krw', models.BigIntegerField(blank=True, null=True)),
                ('status', models.CharField(blank=True, max_length=100, null=True)),
                ('as_of', models.DateField(blank=True, null=True)),
                ('budget_id', models.CharField(blank=True, max_length=64, null=True)),
                ('source_type', models.CharField(blank=True, max_length=64, null=True)),
                ('source_reference', models.TextField(blank=True, null=True)),
                ('is_demo', models.BooleanField(default=False)),
                (
                    'event',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name='finance_records',
                        to='reviews.reviewevent',
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name='RecruitingRecord',
            fields=[
                ('id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('event_id', models.CharField(blank=True, max_length=64, null=True)),
                ('field', models.CharField(blank=True, max_length=100, null=True)),
                ('status', models.CharField(blank=True, max_length=100, null=True)),
                ('as_of', models.DateField(blank=True, null=True)),
                ('source_reference', models.TextField(blank=True, null=True)),
                ('is_demo', models.BooleanField(default=False)),
            ],
        ),
    ]
