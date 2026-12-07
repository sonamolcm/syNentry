from django.db import migrations, models
import django.db.models.deletion


LEGACY_ROLE_DEPARTMENT_MAP = {
    'finance-admin': 'finance',
    'curriculum-manager': 'academic',
    'community-moderator': 'community',
    'operations-analyst': 'leadership',
}


def backfill_legacy_roles(apps, schema_editor):
    AdminRole = apps.get_model('app', 'AdminRole')
    for slug, dept in LEGACY_ROLE_DEPARTMENT_MAP.items():
        AdminRole.objects.filter(slug=slug, department='').update(
            department=dept,
            role_type='department_admin',
        )


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0003_adminrole_user_admin_role_auditlog'),
    ]

    operations = [
        migrations.AddField(
            model_name='adminrole',
            name='department',
            field=models.CharField(
                blank=True,
                choices=[
                    ('growth', 'Growth & Acquisition'),
                    ('community', 'Community Operations'),
                    ('finance', 'Payments & Finance'),
                    ('academic', 'Academic & Pathway'),
                    ('admissions', 'Entrance & Admissions'),
                    ('leadership', 'Leadership'),
                ],
                db_index=True,
                default='',
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name='adminrole',
            name='role_type',
            field=models.CharField(
                choices=[
                    ('department_admin', 'Department Admin'),
                    ('department_staff', 'Department Staff'),
                ],
                default='department_staff',
                max_length=24,
            ),
        ),
        migrations.AddField(
            model_name='auditlog',
            name='actor_role',
            field=models.CharField(blank=True, default='', max_length=100),
        ),
        migrations.AddField(
            model_name='user',
            name='assigned_pathway',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='assigned_staff',
                to='app.pathway',
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='custom_permissions',
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name='user',
            name='department',
            field=models.CharField(
                blank=True,
                choices=[
                    ('growth', 'Growth & Acquisition'),
                    ('community', 'Community Operations'),
                    ('finance', 'Payments & Finance'),
                    ('academic', 'Academic & Pathway'),
                    ('admissions', 'Entrance & Admissions'),
                    ('leadership', 'Leadership'),
                ],
                db_index=True,
                default='',
                max_length=32,
            ),
        ),
        migrations.RunPython(backfill_legacy_roles, migrations.RunPython.noop),
    ]

