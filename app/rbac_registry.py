"""
Central Registry for SyNentry Department Dashboards, Granular RBAC Permissions,
Dynamic Sidebars, Legacy Aliases, and Django Admin Permission Mappings.
"""

DEPARTMENT_CHOICES = (
    ('growth', 'Growth & Acquisition'),
    ('community', 'Community Operations'),
    ('finance', 'Payments & Finance'),
    ('academic', 'Academic & Pathway'),
    ('admissions', 'Entrance & Admissions'),
    ('leadership', 'Leadership'),
)
VALID_DEPARTMENTS = {slug for slug, _ in DEPARTMENT_CHOICES}
DEPARTMENT_LABELS = dict(DEPARTMENT_CHOICES)

ROLE_TYPE_CHOICES = (
    ('department_admin', 'Department Admin'),
    ('department_staff', 'Department Staff'),
)

DEPARTMENT_METADATA = [
    {
        'slug': 'growth',
        'title': 'Growth & Acquisition',
        'subtitle': 'Acquisition funnel, lead signups, OTP-to-paid conversion, and user reports.',
        'icon': 'trending-up',
        'gradient': 'linear-gradient(135deg, #6D28D9 0%, #9333EA 100%)',
        'badge': 'Acquisition',
    },
    {
        'slug': 'community',
        'title': 'Community Operations',
        'subtitle': 'Members, profiles, post moderation, sessions, tasks, support tickets, and engagement.',
        'icon': 'users',
        'gradient': 'linear-gradient(135deg, #0D9488 0%, #059669 100%)',
        'badge': 'Community',
    },
    {
        'slug': 'finance',
        'title': 'Payments & Finance',
        'subtitle': 'Career Pass revenue, Razorpay ledger, member payments, and finance CSV reports.',
        'icon': 'indian-rupee',
        'gradient': 'linear-gradient(135deg, #EA580C 0%, #E11D48 100%)',
        'badge': 'Finance',
    },
    {
        'slug': 'academic',
        'title': 'Academic & Pathway',
        'subtitle': 'Pathways, 6-month curriculum, study sessions, career tools, assessments, and progress.',
        'icon': 'graduation-cap',
        'gradient': 'linear-gradient(135deg, #2563EB 0%, #0891B2 100%)',
        'badge': 'Academic',
    },
    {
        'slug': 'admissions',
        'title': 'Entrance & Admissions',
        'subtitle': 'Readiness evaluation, assessment completion, and eligible member pipeline.',
        'icon': 'award',
        'gradient': 'linear-gradient(135deg, #DB2777 0%, #7C3AED 100%)',
        'badge': 'Admissions',
    },
    {
        'slug': 'leadership',
        'title': 'Leadership',
        'subtitle': 'Executive KPIs, revenue, retention, pathway performance, risks, reports, and audit trail.',
        'icon': 'bar-chart-3',
        'gradient': 'linear-gradient(135deg, #4338CA 0%, #6D28D9 100%)',
        'badge': 'Executive',
    },
]
DEPARTMENT_META_BY_SLUG = {item['slug']: item for item in DEPARTMENT_METADATA}

# Preserves all 16 existing Phase 1 permission codes + adds granular action codes
ADMIN_PERMISSION_CHOICES = (
    # Overview
    ('overview.view', 'Overview — View'),
    # Users & Members
    ('users.view', 'Users — View'),
    ('users.create', 'Users — Create'),
    ('users.edit', 'Users — Edit'),
    ('users.delete', 'Users — Delete'),
    ('users.approve', 'Users — Approve Membership'),
    ('users.manage', 'Users — Manage (Legacy)'),
    ('users.export', 'Users — Export CSV'),
    # Payments & Finance
    ('payments.view', 'Payments — View'),
    ('payments.create', 'Payments — Create'),
    ('payments.edit', 'Payments — Edit'),
    ('payments.delete', 'Payments — Delete'),
    ('payments.approve', 'Payments — Approve'),
    ('payments.export', 'Payments — Export CSV'),
    # Pathways
    ('pathways.view', 'Pathways — View'),
    ('pathways.create', 'Pathways — Create'),
    ('pathways.edit', 'Pathways — Edit'),
    ('pathways.delete', 'Pathways — Delete'),
    ('pathways.publish', 'Pathways — Publish / Visibility'),
    # 6-Month Journey & Tools
    ('journey.view', 'Journey & Tools — View'),
    ('journey.create', 'Journey & Tools — Create'),
    ('journey.edit', 'Journey & Tools — Edit'),
    ('journey.delete', 'Journey & Tools — Delete'),
    ('journey.publish', 'Journey & Tools — Publish / Visibility'),
    ('journey.manage', 'Journey & Tools — Manage (Legacy)'),
    # Assessments
    ('assessments.view', 'Assessments — View'),
    ('assessments.create', 'Assessments — Create'),
    ('assessments.edit', 'Assessments — Edit'),
    ('assessments.delete', 'Assessments — Delete'),
    ('assessments.publish', 'Assessments — Publish / Visibility'),
    ('assessments.manage', 'Assessments — Manage (Legacy)'),
    ('assessments.export', 'Assessments — Export CSV'),
    # Community & CVs
    ('community.view', 'Community — View'),
    ('community.create', 'Community — Create'),
    ('community.edit', 'Community — Edit'),
    ('community.delete', 'Community — Delete'),
    ('community.publish', 'Community — Publish / Visibility'),
    ('community.moderate', 'Community — Moderate (Legacy)'),
    # Support & FAQs
    ('support.view', 'Support & FAQs — View'),
    ('support.create', 'Support & FAQs — Create'),
    ('support.edit', 'Support & FAQs — Edit'),
    ('support.delete', 'Support & FAQs — Delete'),
    ('support.publish', 'Support & FAQs — Publish / Visibility'),
    ('support.approve', 'Support & FAQs — Approve / Resolve'),
    ('support.manage', 'Support & FAQs — Manage (Legacy)'),
    # Audit Logs
    ('audit.view', 'Audit Logs — View'),
)
VALID_ADMIN_PERMISSIONS = {code for code, _ in ADMIN_PERMISSION_CHOICES}

# Legacy alias expansion: preserves existing role behaviour without adding delete/escalated access.
# IMPORTANT: community.moderate does NOT grant community.edit or community.delete (Django Admin change forms remain blocked).
LEGACY_PERM_IMPLICATIONS = {
    'users.manage': {'users.manage', 'users.create', 'users.edit', 'users.approve'},
    'assessments.manage': {'assessments.manage', 'assessments.create', 'assessments.edit', 'assessments.publish'},
    'journey.manage': {'journey.manage', 'journey.create', 'journey.edit', 'journey.publish', 'pathways.view'},
    'support.manage': {'support.manage', 'support.create', 'support.edit', 'support.publish', 'support.approve'},
    'community.moderate': {'community.moderate', 'community.publish', 'community.create'},
}


def expand_permissions(codes) -> set:
    """Expand a sequence of permission codes with backward-compatible legacy aliases."""
    expanded = set()
    for code in codes or ():
        if code not in VALID_ADMIN_PERMISSIONS:
            continue
        expanded.add(code)
        expanded.update(LEGACY_PERM_IMPLICATIONS.get(code, ()))
    return expanded & VALID_ADMIN_PERMISSIONS


# Department isolation boundaries for shared dashboard modules.
# Leadership is strictly aggregate-only and excluded from raw individual payment & support records.
MODULE_ALLOWED_DEPARTMENTS = {
    'users': {'growth', 'community', 'admissions', 'leadership'},
    'payments': {'finance'},
    'pathways': {'academic', 'leadership'},
    'journey': {'academic', 'community', 'leadership'},
    'assessments': {'academic', 'admissions', 'leadership'},
    'community': {'community', 'leadership'},
    'support': {'community'},
    'audit': {'leadership'},
}


# Only sidebar menus backed by actual existing SyNentry database models and views
DEPARTMENT_SIDEBARS = {
    'growth': [
        {
            'key': 'growth-overview',
            'label': 'Growth Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'growth'},
            'any_perms': ('overview.view', 'users.view'),
        },
        {
            'key': 'users',
            'label': 'Leads & Registrations',
            'icon': 'users',
            'url_name': 'dashboard-users',
            'query': 'dept=growth&status=pending',
            'any_perms': ('users.view',),
        },
        {
            'key': 'growth-analytics',
            'label': 'Conversion Analytics',
            'icon': 'trending-up',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'growth', 'section_slug': 'analytics'},
            'any_perms': ('overview.view', 'users.view'),
        },
        {
            'key': 'growth-reports',
            'label': 'Reports',
            'icon': 'file-spreadsheet',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'growth', 'section_slug': 'reports'},
            'any_perms': ('users.export',),
        },
    ],
    'community': [
        {
            'key': 'community-overview',
            'label': 'Community Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'community'},
            'any_perms': ('overview.view', 'community.view', 'users.view', 'support.view'),
        },
        {
            'key': 'users',
            'label': 'Members & Profiles',
            'icon': 'users',
            'url_name': 'dashboard-users',
            'query': 'dept=community',
            'any_perms': ('users.view',),
        },
        {
            'key': 'community',
            'label': 'Discussions & Moderation',
            'icon': 'sparkles',
            'url_name': 'dashboard-community',
            'query': 'dept=community',
            'any_perms': ('community.view',),
        },
        {
            'key': 'community-sessions',
            'label': 'Sessions',
            'icon': 'play-circle',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'community', 'section_slug': 'sessions'},
            'any_perms': ('journey.view', 'community.view'),
        },
        {
            'key': 'community-tasks',
            'label': 'Tasks',
            'icon': 'check-square',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'community', 'section_slug': 'tasks'},
            'any_perms': ('journey.view', 'community.view'),
        },
        {
            'key': 'support',
            'label': 'Support & Member Questions',
            'icon': 'life-buoy',
            'url_name': 'dashboard-support',
            'query': 'dept=community',
            'any_perms': ('support.view',),
            'show_tickets_badge': True,
        },
        {
            'key': 'community-engagement',
            'label': 'Engagement Monitoring',
            'icon': 'activity',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'community', 'section_slug': 'engagement'},
            'any_perms': ('community.view',),
        },
        {
            'key': 'community-follow-ups',
            'label': 'Engagement Follow-ups',
            'icon': 'bell-ring',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'community', 'section_slug': 'follow-ups'},
            'any_perms': ('community.view', 'users.view'),
        },
    ],
    'finance': [
        {
            'key': 'finance-overview',
            'label': 'Finance Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'finance'},
            'any_perms': ('overview.view', 'payments.view'),
        },
        {
            'key': 'payments',
            'label': 'Payment Ledger',
            'icon': 'indian-rupee',
            'url_name': 'dashboard-payments',
            'query': 'dept=finance',
            'any_perms': ('payments.view',),
        },
        {
            'key': 'finance-member-payments',
            'label': 'Member Payments',
            'icon': 'credit-card',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'finance', 'section_slug': 'member-payments'},
            'any_perms': ('payments.view',),
        },
        {
            'key': 'finance-receipts',
            'label': 'Receipts',
            'icon': 'receipt',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'finance', 'section_slug': 'receipts'},
            'any_perms': ('payments.view',),
        },
        {
            'key': 'finance-reconciliation',
            'label': 'Reconciliation',
            'icon': 'scale',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'finance', 'section_slug': 'reconciliation'},
            'any_perms': ('payments.view',),
        },
        {
            'key': 'finance-reports',
            'label': 'Finance Reports',
            'icon': 'file-spreadsheet',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'finance', 'section_slug': 'reports'},
            'any_perms': ('payments.export',),
        },
    ],
    'academic': [
        {
            'key': 'academic-overview',
            'label': 'Academic Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'academic'},
            'any_perms': ('overview.view', 'journey.view', 'assessments.view', 'pathways.view'),
        },
        {
            'key': 'academic-pathways',
            'label': 'Pathways',
            'icon': 'compass',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'academic', 'section_slug': 'pathways'},
            'any_perms': ('pathways.view', 'assessments.view', 'journey.view'),
        },
        {
            'key': 'journey',
            'label': 'Curriculum & Modules',
            'icon': 'map',
            'url_name': 'dashboard-journey',
            'query': 'dept=academic',
            'any_perms': ('journey.view',),
        },
        {
            'key': 'assessments',
            'label': 'Assessments',
            'icon': 'clipboard-check',
            'url_name': 'dashboard-assessments',
            'query': 'dept=academic',
            'any_perms': ('assessments.view',),
        },
        {
            'key': 'academic-progress',
            'label': 'Feedback & Progress Reports',
            'icon': 'bar-chart-2',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'academic', 'section_slug': 'progress'},
            'any_perms': ('assessments.view', 'assessments.export'),
        },
    ],
    'admissions': [
        {
            'key': 'admissions-overview',
            'label': 'Admissions Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'admissions'},
            'any_perms': ('overview.view', 'assessments.view', 'users.view'),
        },
        {
            'key': 'admissions-eligible',
            'label': 'Eligible Members',
            'icon': 'user-check',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'admissions', 'section_slug': 'eligible'},
            'any_perms': ('assessments.view', 'users.view'),
        },
    ],
    'leadership': [
        {
            'key': 'leadership-overview',
            'label': 'Leadership Overview',
            'icon': 'layout-dashboard',
            'url_name': 'dashboard-dept-home',
            'kwargs': {'dept_slug': 'leadership'},
            'any_perms': ('overview.view',),
        },
        {
            'key': 'leadership-acquisition',
            'label': 'Acquisition KPIs',
            'icon': 'trending-up',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'acquisition'},
            'any_perms': ('overview.view', 'users.view'),
        },
        {
            'key': 'leadership-revenue',
            'label': 'Revenue Reports',
            'icon': 'indian-rupee',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'revenue'},
            'any_perms': ('overview.view',),
        },
        {
            'key': 'leadership-performance',
            'label': 'Member Retention & Pathways',
            'icon': 'award',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'performance'},
            'any_perms': ('assessments.view', 'journey.view', 'overview.view'),
        },
        {
            'key': 'leadership-funnel-leakage',
            'label': 'Funnel Leakage',
            'icon': 'filter',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'funnel-leakage'},
            'any_perms': ('overview.view',),
        },
        {
            'key': 'leadership-risks',
            'label': 'Operational Risks',
            'icon': 'alert-triangle',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'risks'},
            'any_perms': ('overview.view', 'community.view'),
        },
        {
            'key': 'leadership-reports',
            'label': 'Management Reports',
            'icon': 'file-spreadsheet',
            'url_name': 'dashboard-dept-section',
            'kwargs': {'dept_slug': 'leadership', 'section_slug': 'reports'},
            'any_perms': ('users.export', 'assessments.export'),
        },
        {
            'key': 'audit',
            'label': 'Audit Logs',
            'icon': 'file-clock',
            'url_name': 'dashboard-audit-logs',
            'query': 'dept=leadership',
            'any_perms': ('audit.view',),
        },
    ],
}

LEGACY_ROLE_DEPARTMENT_MAP = {
    'finance-admin': 'finance',
    'curriculum-manager': 'academic',
    'community-moderator': 'community',
    'operations-analyst': 'leadership',
}

