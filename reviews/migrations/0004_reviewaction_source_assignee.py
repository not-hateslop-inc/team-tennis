from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('reviews', '0003_material_provenance'),
    ]

    operations = [
        migrations.AddField(
            model_name='reviewaction',
            name='source_assignee',
            field=models.CharField(blank=True, max_length=100, verbose_name='원문 담당자'),
        ),
    ]
