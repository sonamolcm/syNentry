import os
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from app.models import AdminRole, User


DEPARTMENT_ADMIN_SPECS = [
    {
        'username': 'growth_admin',
        'phone_number': '9000000101',
        'full_name': 'Growth & Acquisition Admin',
        'department': 'growth',
        'role_slugs': ('growth-admin',),
        'env_var': 'GROWTH_ADMIN_INITIAL_PASSWORD',
    },
    {
        'username': 'community_admin',
        'phone_number': '9000000102',
        'full_name': 'Community Operations Admin',
        'department': 'community',
        'role_slugs': ('community-admin', 'community-moderator'),
        'env_var': 'COMMUNITY_ADMIN_INITIAL_PASSWORD',
    },
    {
        'username': 'finance_admin',
        'phone_number': '9000000103',
        'full_name': 'Payments & Finance Admin',
        'department': 'finance',
        'role_slugs': ('finance-admin',),
        'env_var': 'FINANCE_ADMIN_INITIAL_PASSWORD',
    },
    {
        'username': 'academic_admin',
        'phone_number': '9000000104',
        'full_name': 'Academic & Pathway Admin',
        'department': 'academic',
        'role_slugs': ('academic-admin', 'curriculum-manager'),
        'env_var': 'ACADEMIC_ADMIN_INITIAL_PASSWORD',
    },
    {
        'username': 'admissions_admin',
        'phone_number': '9000000105',
        'full_name': 'Entrance & Admissions Admin',
        'department': 'admissions',
        'role_slugs': ('admissions-admin',),
        'env_var': 'ADMISSIONS_ADMIN_INITIAL_PASSWORD',
    },
    {
        'username': 'leadership_admin',
        'phone_number': '9000000106',
        'full_name': 'Leadership Admin',
        'department': 'leadership',
        'role_slugs': ('leadership-admin', 'operations-analyst'),
        'env_var': 'LEADERSHIP_ADMIN_INITIAL_PASSWORD',
    },
]


class Command(BaseCommand):
    help = (
        'Idempotently provisions missing initial department admin accounts using passwords '
        'from environment variables. Never alters Super Admin and never logs passwords. '
        'Use --sync-passwords to explicitly update existing department admin passwords from env vars, '
        'and --no-force-password-change to allow direct dashboard login without a first-login reset.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--sync-passwords',
            action='store_true',
            help='Update passwords for existing accounts among the 6 department admins from env vars (preserves roles, permissions, status, and assigned_pathway).',
        )
        parser.add_argument(
            '--no-force-password-change',
            action='store_true',
            help='Do not require a forced password change on first login (direct dashboard redirect).',
        )

    def handle(self, *args, **options):
        sync_passwords = bool(options.get('sync_passwords'))
        force_change = not bool(options.get('no_force_password_change'))
        created = []
        updated = []
        skipped = []
        missing_env = []
        missing_roles = []

        for spec in DEPARTMENT_ADMIN_SPECS:
            username = spec['username']
            existing = User.objects.filter(
                Q(username__iexact=username) | Q(phone_number=spec['phone_number'])
            ).first()
            if existing:
                if existing.is_superuser:
                    skipped.append(username)
                    self.stdout.write(f"SKIPPED (Super Admin protected): {username}")
                    continue
                if not sync_passwords:
                    skipped.append(username)
                    self.stdout.write(f"SKIPPED (already exists, credentials preserved): {username}")
                    continue

                new_password = os.getenv(spec['env_var'], '').strip()
                if not new_password:
                    missing_env.append(spec['env_var'])
                    continue

                existing.set_password(new_password)
                existing.set_must_change_password(force_change, save=False)
                existing.save(update_fields=['password', 'custom_permissions', 'updated_at'])
                updated.append(username)
                self.stdout.write(
                    self.style.SUCCESS(
                        f"UPDATED PASSWORD: {username} (preserved role, permissions, status & pathway; must_change_password={force_change})"
                    )
                )
                continue

            role = None
            for slug in spec['role_slugs']:
                role = AdminRole.objects.filter(slug=slug, is_active=True).first()
                if role:
                    break
            if not role:
                role = AdminRole.objects.filter(
                    department=spec['department'],
                    role_type='department_admin',
                    is_active=True,
                ).first()
            if not role:
                missing_roles.append(spec['role_slugs'][0])
                continue

            initial_password = os.getenv(spec['env_var'], '').strip()
            if not initial_password:
                missing_env.append(spec['env_var'])
                continue

            user = User.objects.create_user(
                phone_number=spec['phone_number'],
                username=username,
                full_name=spec['full_name'],
                password=initial_password,
                is_staff=True,
                is_superuser=False,
                is_phone_verified=True,
                is_profile_completed=True,
                department=spec['department'],
                admin_role=role,
            )
            user.set_must_change_password(force_change)
            created.append(username)
            self.stdout.write(
                self.style.SUCCESS(
                    f"CREATED: {username} (department={spec['department']}, role={role.slug}, must_change_password={force_change})"
                )
            )

        if missing_roles:
            raise CommandError(
                f"Missing required AdminRole preset(s): {', '.join(missing_roles)}. Run seed_synentry first."
            )
        if missing_env:
            raise CommandError(
                f"Missing required initial password environment variable(s): {', '.join(missing_env)}."
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Department admin provisioning complete. Created: {len(created)}, Updated: {len(updated)}, Skipped: {len(skipped)}."
            )
        )

