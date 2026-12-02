from django.db import migrations, models


def set_demo_action_roles(apps, schema_editor):
    actions = apps.get_model('reviews', 'ReviewAction').objects.using(schema_editor.connection.alias)
    actions.filter(demo_key='evt-015-presentation-materials').update(assignee_role='operations')
    actions.filter(demo_key='evt-015-environment-check').update(assignee_role='education')


class Migration(migrations.Migration):
    dependencies = [
        ('reviews', '0005_protected_records'),
    ]

    operations = [
        migrations.AddField(
            model_name='reviewaction',
            name='assignee_role',
            field=models.CharField(
                blank=True,
                choices=[('ceo', 'CEO'), ('education', '교육·지식관리부'), ('finance', '재무·회계부'), ('operations', '운영·기획부')],
                max_length=16,
                verbose_name='담당 역할',
            ),
        ),
        migrations.RunPython(set_demo_action_roles, migrations.RunPython.noop),
    ]
