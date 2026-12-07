import csv
import hashlib
import json
import time
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import (
    ADMIN_PERMISSION_CHOICES,
    VALID_ADMIN_PERMISSIONS,
    AdminRole,
    AssessmentQuestion,
    AuditLog,
    CareerTool,
    CommunityPost,
    CommunityStory,
    HelpFAQ,
    JourneyMonth,
    JourneyTask,
    MembershipPayment,
    MembershipPlan,
    OTPVerification,
    Pathway,
    PostComment,
    StudySession,
    SupportTicket,
    User,
    UserAssessmentSubmission,
    UserCVDocument,
    UserFollow,
    UserSessionProgress,
    UserTaskProgress,
)
from .rbac_registry import (
    DEPARTMENT_CHOICES,
    DEPARTMENT_LABELS,
    DEPARTMENT_METADATA,
    DEPARTMENT_META_BY_SLUG,
    DEPARTMENT_SIDEBARS,
    MODULE_ALLOWED_DEPARTMENTS,
    ROLE_TYPE_CHOICES,
    VALID_DEPARTMENTS,
)

SENSITIVE_AUDIT_KEYS = (
    'password',
    'password1',
    'password2',
    'otp',
    'otp_code',
    'token',
    'refresh',
    'access',
    'secret',
    'signature',
    'razorpay_signature',
    'authorization',
    'csrfmiddlewaretoken',
    'cookie',
)


def sanitize_audit_data(value):
    """Recursively scrub secrets before persisting audit change payloads."""
    if isinstance(value, dict):
        cleaned = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(secret_key in key_lower for secret_key in SENSITIVE_AUDIT_KEYS):
                cleaned[k] = '[REDACTED]'
            else:
                cleaned[k] = sanitize_audit_data(v)
        return cleaned
    if isinstance(value, list):
        return [sanitize_audit_data(item) for item in value]
    return value


def get_client_ip(request):
    if not request:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def record_audit_log(
    request,
    *,
    action: str,
    module: str,
    summary: str,
    target_type: str = '',
    target_id: str = '',
    target_repr: str = '',
    changes=None,
    actor_override=None,
    actor_identifier_override: str = '',
):
    actor = actor_override
    if actor is None and request is not None and getattr(request, 'user', None) and request.user.is_authenticated:
        actor = request.user

    if actor_identifier_override:
        actor_identifier = actor_identifier_override[:150]
    elif actor is not None:
        actor_identifier = (actor.username or actor.phone_number or f'user:{actor.pk}')[:150]
    else:
        actor_identifier = 'anonymous'

    actor_role = actor.get_admin_role_label()[:100] if actor is not None else ''

    return AuditLog.objects.create(
        actor=actor,
        actor_identifier=actor_identifier,
        actor_role=actor_role,
        action=action[:60],
        module=module[:40],
        target_type=target_type[:80],
        target_id=str(target_id)[:64],
        target_repr=target_repr[:255],
        summary=summary[:500],
        changes=sanitize_audit_data(changes or {}),
        ip_address=get_client_ip(request),
    )


def _first_permitted_dashboard_url(user) -> str | None:
    ordered = (
        ('overview.view', 'dashboard-overview'),
        ('users.view', 'dashboard-users'),
        ('payments.view', 'dashboard-payments'),
        ('assessments.view', 'dashboard-assessments'),
        ('journey.view', 'dashboard-journey'),
        ('community.view', 'dashboard-community'),
        ('support.view', 'dashboard-support'),
        ('audit.view', 'dashboard-audit-logs'),
    )
    for perm_code, url_name in ordered:
        if user.has_admin_perm(perm_code):
            return url_name
    if user.is_superuser:
        return 'dashboard-roles'
    return None


def _build_sidebar_item_url(item: dict) -> str:
    url = reverse(item['url_name'], kwargs=item.get('kwargs'))
    if item.get('query'):
        url = f"{url}?{item['query']}"
    return url


def _department_sidebar_for_user(user, dept_slug: str) -> list:
    if not dept_slug or dept_slug not in DEPARTMENT_SIDEBARS:
        return []
    items = []
    for item in DEPARTMENT_SIDEBARS[dept_slug]:
        allowed = bool(
            user
            and user.is_authenticated
            and (user.is_superuser or any(user.has_admin_perm(p) for p in item.get('any_perms', ())))
        )
        if allowed:
            items.append(
                {
                    'key': item['key'],
                    'label': item['label'],
                    'icon': item['icon'],
                    'url': _build_sidebar_item_url(item),
                    'show_tickets_badge': item.get('show_tickets_badge', False),
                }
            )
    return items


def _user_landing_href(user) -> str:
    if not user or not user.is_authenticated or not user.is_active:
        return reverse('dashboard-login')
    if user.is_superuser:
        return reverse('dashboard-overview')
    eff_dept = user.effective_department
    if eff_dept:
        sidebar = _department_sidebar_for_user(user, eff_dept)
        if sidebar:
            return sidebar[0]['url']
        return reverse('dashboard-dept-home', kwargs={'dept_slug': eff_dept})
    fallback_name = _first_permitted_dashboard_url(user)
    if fallback_name:
        return reverse(fallback_name)
    return reverse('dashboard-login')


def _resolve_active_dept(request, dept_override: str = '') -> str:
    if dept_override and dept_override in VALID_DEPARTMENTS:
        return dept_override
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return ''
    if user.is_superuser:
        req_dept = request.GET.get('dept', '').strip()
        return req_dept if req_dept in VALID_DEPARTMENTS else ''
    return user.effective_department


def _base_context(request, active_page: str, dept_override: str = '') -> dict:
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        perms = user.get_admin_permissions()
        is_super = bool(user.is_superuser)
        is_unassigned = bool(
            user.is_staff and not user.is_superuser and not user.admin_role_id and not user.department
        )
        eff_dept = user.effective_department
    else:
        perms = set()
        is_super = False
        is_unassigned = False
        eff_dept = ''

    admin_perms = {code.replace('.', '_'): (code in perms) for code, _ in ADMIN_PERMISSION_CHOICES}
    admin_perms['is_super_admin'] = is_super
    admin_perms['is_unassigned_staff'] = is_unassigned

    current_dept = _resolve_active_dept(request, dept_override=dept_override)
    sidebar_items = _department_sidebar_for_user(user, current_dept) if current_dept else []

    if current_dept and current_dept in DEPARTMENT_META_BY_SLUG:
        current_dashboard_title = DEPARTMENT_META_BY_SLUG[current_dept]['title']
    elif is_super:
        current_dashboard_title = 'Super Admin Home'
    else:
        current_dashboard_title = 'SyNentry Admin'

    show_back_to_admin_home = bool(is_super and current_dept)
    brand_home_url = (
        reverse('dashboard-dept-home', kwargs={'dept_slug': current_dept})
        if current_dept
        else _user_landing_href(user)
    )

    return {
        'active_page': active_page,
        'open_tickets_badge': SupportTicket.objects.filter(status='open').count(),
        'admin_perms': admin_perms,
        'current_dept': current_dept,
        'current_dept_meta': DEPARTMENT_META_BY_SLUG.get(current_dept),
        'current_dashboard_title': current_dashboard_title,
        'effective_user_dept': eff_dept,
        'sidebar_items': sidebar_items,
        'department_cards': DEPARTMENT_METADATA,
        'show_back_to_admin_home': show_back_to_admin_home,
        'brand_home_url': brand_home_url,
    }


def _render_forbidden(request, message: str = 'You do not have permission to access this module.'):
    ctx = _base_context(request, 'forbidden')
    ctx.update(
        {
            'forbidden_message': message,
            'fallback_href': _user_landing_href(request.user),
        }
    )
    return render(request, 'dashboard/forbidden.html', ctx, status=403)


def _is_valid_admin_session(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser))


def admin_perm_required(perm_code, module: str | None = None):
    """Enforces active staff login, department isolation, and granular RBAC permission."""
    required_perms = (perm_code,) if isinstance(perm_code, str) else tuple(perm_code)

    def decorator(view_func):
        @never_cache
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if not _is_valid_admin_session(user):
                return redirect(f"/dashboard/login/?next={request.get_full_path()}")

            if not user.is_superuser:
                req_dept = request.GET.get('dept', '').strip()
                eff_dept = user.effective_department
                if req_dept and req_dept != eff_dept:
                    return _render_forbidden(
                        request,
                        'You cannot switch to or view another department dashboard.',
                    )

                if eff_dept and module and module in MODULE_ALLOWED_DEPARTMENTS:
                    if eff_dept not in MODULE_ALLOWED_DEPARTMENTS[module]:
                        return _render_forbidden(
                            request,
                            'This module belongs to a different department.',
                        )

                if not any(user.has_admin_perm(p) for p in required_perms):
                    if required_perms == ('overview.view',) and request.method == 'GET' and not eff_dept:
                        fallback = _first_permitted_dashboard_url(user)
                        if fallback and fallback != 'dashboard-overview':
                            return redirect(fallback)
                    return _render_forbidden(request)

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def dept_perm_required(dept_slug_kwarg: str = 'dept_slug', any_perms=()):
    """Enforces department membership and optional module permissions on department routes."""

    def decorator(view_func):
        @never_cache
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if not _is_valid_admin_session(user):
                return redirect(f"/dashboard/login/?next={request.get_full_path()}")

            dept_slug = kwargs.get(dept_slug_kwarg, '')
            if dept_slug not in VALID_DEPARTMENTS:
                raise Http404('Department dashboard not found.')

            if not user.can_access_department(dept_slug):
                return _render_forbidden(
                    request,
                    f"You are not authorized to access the {DEPARTMENT_LABELS.get(dept_slug, dept_slug)} dashboard.",
                )

            if not user.is_superuser and any_perms and not any(user.has_admin_perm(p) for p in any_perms):
                return _render_forbidden(request)

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def super_admin_required(view_func):
    """Restricts Super Admin Home and RBAC Governance strictly to active is_superuser=True accounts."""

    @never_cache
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = request.user
        if not _is_valid_admin_session(user):
            return redirect(f"/dashboard/login/?next={request.get_full_path()}")

        if not user.is_superuser:
            return _render_forbidden(request, 'Only Super Admin accounts can access this area.')

        return view_func(request, *args, **kwargs)

    return _wrapped


def _safe_next_url(request, fallback_name: str) -> str:
    candidate = request.POST.get('next') or request.META.get('HTTP_REFERER') or ''
    if candidate and url_has_allowed_host_and_scheme(candidate, allowed_hosts={request.get_host()}):
        return candidate
    return fallback_name


def _safe_csv_cell(val) -> str:
    if val is None:
        return ''
    s = str(val)
    if not s:
        return ''
    if s.startswith(('=', '@', '\t', '\r')):
        return "'" + s
    if s[0] in ('+', '-'):
        if not (s[0] == '+' and s[1:].replace(' ', '').isdigit()):
            return "'" + s
    return s


def _scope_users_queryset(user, qs):
    if user and not user.is_superuser and getattr(user, 'assigned_pathway_id', None):
        qs = qs.filter(selected_pathway_id=user.assigned_pathway_id)
    return qs


def _scope_assessments_queryset(user, qs):
    if user and not user.is_superuser and getattr(user, 'assigned_pathway_id', None):
        qs = qs.filter(pathway_id=user.assigned_pathway_id)
    return qs


def _filtered_users_queryset(request):
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'all')

    users = (
        User.objects.filter(is_superuser=False)
        .select_related('selected_pathway', 'admin_role')
        .order_by('-created_at')
    )
    users = _scope_users_queryset(request.user, users)
    if q:
        users = users.filter(
            Q(full_name__istartswith=q)
            | Q(phone_number__istartswith=q)
            | Q(career_pass_id__istartswith=q)
            | Q(place__istartswith=q)
        )
    if status_filter == 'members':
        users = users.filter(is_member=True)
    elif status_filter == 'pending':
        users = users.filter(is_member=False)
    elif status_filter == 'assessed':
        users = users.filter(is_assessment_completed=True)

    return users, q, status_filter


def _filtered_payments_queryset(request):
    status_filter = request.GET.get('status', 'all')
    payments = MembershipPayment.objects.select_related('user', 'plan').order_by('-created_at')
    if status_filter in ('paid', 'cancelled', 'created', 'failed'):
        payments = payments.filter(status=status_filter)
    return payments, status_filter


def _super_admin_cards_with_metrics() -> list:
    total_users = User.objects.count()
    pending_leads = User.objects.filter(is_member=False).count()
    active_members = User.objects.filter(is_member=True).count()
    posts_count = CommunityPost.objects.filter(is_active=True).count()
    open_tickets = SupportTicket.objects.filter(status='open').count()
    paid_revenue = int(MembershipPayment.objects.filter(status='paid').aggregate(t=Sum('amount'))['t'] or 0)
    paid_orders = MembershipPayment.objects.filter(status='paid').count()
    pathways_count = Pathway.objects.filter(is_active=True).count()
    assessments_done = UserAssessmentSubmission.objects.filter(status='completed').count()
    eligible_pool = User.objects.filter(is_member=True, is_assessment_completed=True).count()
    avg_readiness = round(
        UserAssessmentSubmission.objects.filter(status='completed').aggregate(avg=Avg('readiness_score'))['avg']
        or 0
    )
    audit_count = AuditLog.objects.count()
    staff_count = User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).count()

    if paid_revenue >= 100000:
        revenue_display = f'₹{paid_revenue / 100000:.1f}L'
    else:
        revenue_display = f'₹{paid_revenue:,}'

    card_visuals = {
        'growth': {
            'headline': f'{total_users:,}',
            'subtext': f'{pending_leads:,} pending leads',
            'metric': f'{total_users} Users · {pending_leads} Leads',
            'card_bg': 'linear-gradient(145deg, #6D28D9 0%, #8B5CF6 55%, #A855F7 100%)',
            'card_shadow': '0 14px 30px rgba(109, 40, 217, 0.28)',
        },
        'community': {
            'headline': f'{active_members:,}',
            'subtext': f'{posts_count:,} posts · {open_tickets} open',
            'metric': f'{active_members} Members · {posts_count} Posts · {open_tickets} Open Support',
            'card_bg': 'linear-gradient(145deg, #DB2777 0%, #EC4899 55%, #F472B6 100%)',
            'card_shadow': '0 14px 30px rgba(219, 39, 119, 0.26)',
        },
        'finance': {
            'headline': revenue_display,
            'subtext': f'{paid_orders:,} paid orders',
            'metric': f'₹{paid_revenue} Revenue · {paid_orders} Paid',
            'card_bg': 'linear-gradient(145deg, #059669 0%, #10B981 55%, #2DD4BF 100%)',
            'card_shadow': '0 14px 30px rgba(5, 150, 105, 0.26)',
        },
        'academic': {
            'headline': f'{assessments_done:,}',
            'subtext': f'{pathways_count} active pathways',
            'metric': f'{pathways_count} Pathways · {assessments_done} Assessments',
            'card_bg': 'linear-gradient(145deg, #EA580C 0%, #F59E0B 58%, #FCD34D 100%)',
            'card_shadow': '0 14px 30px rgba(234, 88, 12, 0.26)',
        },
        'admissions': {
            'headline': f'{eligible_pool:,}',
            'subtext': f'{avg_readiness}% avg readiness',
            'metric': f'{assessments_done} Assessed · {avg_readiness}% Avg Readiness',
            'card_bg': 'linear-gradient(145deg, #2563EB 0%, #3B82F6 55%, #60A5FA 100%)',
            'card_shadow': '0 14px 30px rgba(37, 99, 235, 0.26)',
        },
        'leadership': {
            'headline': f'{audit_count:,}',
            'subtext': f'{staff_count} staff accounts',
            'metric': f'₹{paid_revenue} Revenue · {audit_count} Audit Logs',
            'card_bg': 'linear-gradient(145deg, #6366F1 0%, #8B5CF6 55%, #C084FC 100%)',
            'card_shadow': '0 14px 30px rgba(99, 102, 241, 0.26)',
        },
    }
    cards = []
    for meta in DEPARTMENT_METADATA:
        card = dict(meta)
        vis = card_visuals.get(meta['slug'], {})
        card.update(vis)
        card['url'] = reverse('dashboard-dept-home', kwargs={'dept_slug': meta['slug']})
        cards.append(card)
    return cards


def _super_admin_home_context(request) -> dict:
    """Builds real-DB Super Admin Home context: 6 cards, System Overview trend chart, recent audit activity."""
    range_key = request.GET.get('range', '7d').strip().lower()
    if range_key not in ('7d', '30d', '90d', '1y'):
        range_key = '7d'

    now_local = timezone.localtime(timezone.now())
    today = now_local.date()

    # Build time buckets (daily for 7D, 6x5-day buckets for 30D, 6x15-day buckets for 90D, 6 monthly buckets for 1Y)
    bucket_labels = []
    bucket_ranges = []
    if range_key == '7d':
        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            bucket_labels.append(d.strftime('%a'))
            bucket_ranges.append((d, d))
    elif range_key == '30d':
        for i in range(5, -1, -1):
            end_d = today - timedelta(days=i * 5)
            start_d = end_d - timedelta(days=4)
            bucket_labels.append(end_d.strftime('%d %b'))
            bucket_ranges.append((start_d, end_d))
    elif range_key == '90d':
        for i in range(5, -1, -1):
            end_d = today - timedelta(days=i * 15)
            start_d = end_d - timedelta(days=14)
            bucket_labels.append(end_d.strftime('%d %b'))
            bucket_ranges.append((start_d, end_d))
    else:
        for i in range(5, -1, -1):
            m = today.month - i
            y = today.year
            while m <= 0:
                m += 12
                y -= 1
            start_d = today.replace(year=y, month=m, day=1)
            next_m = m + 1
            next_y = y
            if next_m > 12:
                next_m = 1
                next_y += 1
            end_d = today.replace(year=next_y, month=next_m, day=1) - timedelta(days=1)
            bucket_labels.append(start_d.strftime('%b'))
            bucket_ranges.append((start_d, end_d))

    # Real cumulative totals up to each bucket end date (timezone-safe in Python)
    user_dates = [
        (timezone.localtime(dt).date(), is_mem)
        for dt, is_mem in User.objects.values_list('created_at', 'is_member')
        if dt is not None
    ]
    payment_dates = [
        (timezone.localtime(dt).date(), int(amt or 0))
        for dt, amt in MembershipPayment.objects.filter(status='paid').values_list('created_at', 'amount')
        if dt is not None
    ]

    series_users = []
    series_members = []
    series_revenue = []
    for _, end_d in bucket_ranges:
        series_users.append(sum(1 for d, _ in user_dates if d <= end_d))
        series_members.append(sum(1 for d, is_mem in user_dates if is_mem and d <= end_d))
        series_revenue.append(sum(amt for d, amt in payment_dates if d <= end_d))

    module_styles = {
        'auth': ('user-plus', '#EFF6FF', '#2563EB'),
        'roles': ('shield-check', '#ECFDF5', '#059669'),
        'users': ('users', '#EFF6FF', '#2563EB'),
        'exports': ('download', '#FFFBEB', '#D97706'),
        'payments': ('credit-card', '#FFFBEB', '#D97706'),
        'assessments': ('clipboard-check', '#F5F3FF', '#7C3AED'),
        'journey': ('map', '#F5F3FF', '#7C3AED'),
        'community': ('sparkles', '#ECFDF5', '#059669'),
        'support': ('life-buoy', '#FFF1F2', '#E11D48'),
    }
    recent_audits = []
    for log in AuditLog.objects.select_related('actor').order_by('-created_at', '-id')[:5]:
        icon, bg, fg = module_styles.get(log.module, ('activity', '#F5F3FF', '#7C3AED'))
        recent_audits.append(
            {
                'summary': log.summary,
                'actor': log.actor_identifier or (log.actor.username if log.actor else 'System'),
                'actor_role': log.actor_role or 'Super Admin',
                'created_at': log.created_at,
                'icon': icon,
                'bg': bg,
                'fg': fg,
            }
        )

    pathways = Pathway.objects.annotate(member_count=Count('users')).order_by('order')
    pathway_labels = [p.title for p in pathways]
    pathway_counts = [p.member_count for p in pathways]
    pathway_colors = [p.accent_color or '#7C3AED' for p in pathways]

    overall_bar_labels = [
        'Users',
        'Verified',
        'Members',
        'Paid Orders',
        'Assessed',
        'Posts',
    ]
    overall_bar_counts = [
        User.objects.count(),
        User.objects.filter(is_phone_verified=True).count(),
        User.objects.filter(is_member=True).count(),
        MembershipPayment.objects.filter(status='paid').count(),
        UserAssessmentSubmission.objects.filter(status='completed').count(),
        CommunityPost.objects.filter(is_active=True).count(),
    ]

    return {
        'cards': _super_admin_cards_with_metrics(),
        'staff_count': User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).count(),
        'roles_count': AdminRole.objects.count(),
        'audit_count': AuditLog.objects.count(),
        'open_tickets_count': SupportTicket.objects.filter(status='open').count(),
        'active_range': range_key,
        'overview_labels_json': json.dumps(bucket_labels),
        'overview_users_json': json.dumps(series_users),
        'overview_members_json': json.dumps(series_members),
        'overview_revenue_json': json.dumps(series_revenue),
        'overall_bar_labels_json': json.dumps(overall_bar_labels),
        'overall_bar_counts_json': json.dumps(overall_bar_counts),
        'pathway_labels_json': json.dumps(pathway_labels),
        'pathway_counts_json': json.dumps(pathway_counts),
        'pathway_colors_json': json.dumps(pathway_colors),
        'recent_audits': recent_audits,
    }


def _overview_chart_context(dept_slug: str = '', user=None) -> dict:
    assigned_pid = (
        getattr(user, 'assigned_pathway_id', None)
        if user and not user.is_superuser
        else None
    )

    users_qs = _scope_users_queryset(user, User.objects.all())
    assessments_qs = _scope_assessments_queryset(user, UserAssessmentSubmission.objects.all())
    payments_qs = MembershipPayment.objects.all()
    posts_qs = CommunityPost.objects.filter(is_active=True)
    tickets_qs = SupportTicket.objects.filter(status='open')
    pathways = Pathway.objects.annotate(member_count=Count('users')).order_by('order')

    if assigned_pid:
        payments_qs = payments_qs.filter(user__selected_pathway_id=assigned_pid)
        posts_qs = posts_qs.filter(author__selected_pathway_id=assigned_pid)
        tickets_qs = tickets_qs.filter(user__selected_pathway_id=assigned_pid)
        pathways = pathways.filter(pk=assigned_pid)

    total_users = users_qs.count()
    registered_users = users_qs.filter(is_profile_completed=True).count()
    active_members = users_qs.filter(is_member=True).count()
    pathway_selected = users_qs.filter(selected_pathway__isnull=False).count()
    assessments_done = assessments_qs.filter(status='completed').count()

    paid_qs = payments_qs.filter(status='paid')
    total_revenue = paid_qs.aggregate(total=Sum('amount'))['total'] or 0
    paid_count = paid_qs.count()

    avg_readiness = (
        assessments_qs.filter(status='completed').aggregate(avg=Avg('readiness_score'))['avg']
        or 0
    )

    posts_count = posts_qs.count()
    open_tickets = tickets_qs.count()

    pathway_labels = [p.title for p in pathways]
    pathway_counts = [p.member_count for p in pathways]
    pathway_colors = [p.accent_color or '#7C3AED' for p in pathways]

    funnel_labels = ['Verified OTP', 'Registered', 'Paid', 'Pathway', 'Assessed']
    funnel_counts = [
        users_qs.filter(is_phone_verified=True).count(),
        registered_users,
        active_members,
        pathway_selected,
        assessments_done,
    ]

    recent_users = users_qs.select_related('selected_pathway').order_by('-created_at')[:6]
    recent_payments = payments_qs.select_related('user').order_by('-created_at')[:6]

    return {
        'total_users': total_users,
        'active_members': active_members,
        'total_revenue': int(total_revenue),
        'paid_count': paid_count,
        'assessments_done': assessments_done,
        'avg_readiness': round(avg_readiness),
        'posts_count': posts_count,
        'open_tickets': open_tickets,
        'recent_users': recent_users,
        'recent_payments': recent_payments,
        'pathway_labels_json': json.dumps(pathway_labels),
        'pathway_counts_json': json.dumps(pathway_counts),
        'pathway_colors_json': json.dumps(pathway_colors),
        'funnel_labels_json': json.dumps(funnel_labels),
        'funnel_counts_json': json.dumps(funnel_counts),
        'dept_slug': dept_slug,
    }


def _login_throttle_keys(request, username: str) -> tuple[str, str]:
    ip = get_client_ip(request) or 'unknown'
    norm_user = (username or '').strip().lower()
    user_hash = hashlib.sha256(f'{ip}:{norm_user}'.encode('utf-8')).hexdigest()[:32]
    ip_hash = hashlib.sha256(ip.encode('utf-8')).hexdigest()[:32]
    return f'synentry:login_fail:u:{user_hash}', f'synentry:login_fail:ip:{ip_hash}'


def _is_login_throttled(request, username: str) -> bool:
    max_attempts = int(getattr(settings, 'ADMIN_LOGIN_MAX_ATTEMPTS', 5))
    max_ip_attempts = max(max_attempts * 4, 20)
    u_key, ip_key = _login_throttle_keys(request, username)
    return int(cache.get(u_key, 0)) >= max_attempts or int(cache.get(ip_key, 0)) >= max_ip_attempts


def _record_failed_login_attempt(request, username: str) -> None:
    lockout = int(getattr(settings, 'ADMIN_LOGIN_LOCKOUT_SECONDS', 900))
    u_key, ip_key = _login_throttle_keys(request, username)
    cache.set(u_key, int(cache.get(u_key, 0)) + 1, timeout=lockout)
    cache.set(ip_key, int(cache.get(ip_key, 0)) + 1, timeout=lockout)


def _clear_failed_login_attempts(request, username: str) -> None:
    u_key, _ = _login_throttle_keys(request, username)
    cache.delete(u_key)


@never_cache
def dashboard_login(request):
    if _is_valid_admin_session(request.user):
        if request.user.must_change_password:
            return redirect('dashboard-change-password')
        return redirect(_user_landing_href(request.user))

    error = None
    http_status = 200
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        if not username or not password:
            error = 'Please enter both username and password.'
            return render(request, 'dashboard/login.html', {'error': error}, status=400)

        if _is_login_throttled(request, username):
            record_audit_log(
                request,
                action='admin.login_throttled',
                module='auth',
                summary='Admin login temporarily throttled after repeated failed attempts',
                changes={'throttled': True},
                actor_override=None,
                actor_identifier_override=username[:80] or 'unknown',
            )
            error = 'Too many failed login attempts. Please wait before trying again.'
            return render(request, 'dashboard/login.html', {'error': error}, status=429)

        user = authenticate(request, username=username, password=password)
        if user is not None and user.is_active and (user.is_staff or user.is_superuser):
            _clear_failed_login_attempts(request, username)
            login(request, user)
            request.session.cycle_key()
            request.session['_admin_login_at'] = time.time()
            record_audit_log(
                request,
                action='admin.login',
                module='auth',
                summary=f"Admin login succeeded for {user.username or user.phone_number}",
                target_type='User',
                target_id=str(user.id),
                target_repr=str(user),
                actor_override=user,
            )
            if user.must_change_password:
                return redirect('dashboard-change-password')

            next_url = request.GET.get('next') or ''
            if (
                next_url
                and not user.effective_department
                and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()})
            ):
                return redirect(next_url)
            if (
                next_url
                and user.effective_department
                and f"/dept/{user.effective_department}/" in next_url
                and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()})
            ):
                return redirect(next_url)
            return redirect(_user_landing_href(user))

        _record_failed_login_attempt(request, username)
        record_audit_log(
            request,
            action='admin.login_failed',
            module='auth',
            summary=f"Failed admin login attempt for '{username[:80] or 'unknown'}'",
            changes={'attempted_username': username[:80]},
            actor_override=None,
            actor_identifier_override=username[:80] or 'unknown',
        )
        error = 'Invalid credentials or account inactive.'
        http_status = 401

    return render(request, 'dashboard/login.html', {'error': error}, status=http_status)


@never_cache
def dashboard_force_password_change(request):
    """Mandatory first-login password change for newly provisioned department accounts."""
    user = request.user
    if not _is_valid_admin_session(user):
        return redirect('dashboard-login')

    error = None
    if request.method == 'POST':
        current_password = request.POST.get('current_password', '')
        new_password = request.POST.get('new_password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not current_password or not new_password or not confirm_password:
            error = 'All password fields are required.'
        elif not user.check_password(current_password):
            error = 'Current password is incorrect.'
        elif new_password != confirm_password:
            error = 'New password and confirmation do not match.'
        elif new_password == current_password:
            error = 'New password must be different from your temporary password.'
        else:
            try:
                validate_password(new_password, user=user)
            except ValidationError as exc:
                error = ' '.join(exc.messages)
            else:
                user.set_password(new_password)
                user.set_must_change_password(False, save=False)
                user.save(update_fields=['password', 'custom_permissions', 'updated_at'])
                update_session_auth_hash(request, user)
                request.session.cycle_key()
                request.session['_admin_login_at'] = time.time()
                record_audit_log(
                    request,
                    action='admin.password_changed',
                    module='auth',
                    summary=f"Password updated on first login for {user.username or user.phone_number}",
                    target_type='User',
                    target_id=str(user.id),
                    target_repr=str(user),
                    changes={'first_login_password_change': True},
                )
                messages.success(request, 'Your password has been updated securely.')
                return redirect(_user_landing_href(user))

    return render(
        request,
        'dashboard/change_password.html',
        {
            'error': error,
            'is_forced': user.must_change_password,
        },
    )


def dashboard_logout(request):
    if request.user.is_authenticated:
        record_audit_log(
            request,
            action='admin.logout',
            module='auth',
            summary=f"Admin logout by {request.user.username or request.user.phone_number}",
            target_type='User',
            target_id=str(request.user.id),
            target_repr=str(request.user),
        )
    logout(request)
    return redirect('dashboard-login')


@never_cache
def dashboard_overview(request):
    """
    Entry router for `/dashboard/`:
    - Super Admin -> Super Admin Home with 6 Department Dashboard cards.
    - Department Admin / Department Staff -> 403 Forbidden (must use assigned department URL).
    - Legacy custom non-dept roles & unassigned staff -> preserved overview/redirect behavior.
    """
    user = request.user
    if not _is_valid_admin_session(user):
        return redirect(f"/dashboard/login/?next={request.get_full_path()}")

    if user.is_superuser:
        ctx = _base_context(request, 'super-home')
        ctx.update(_super_admin_home_context(request))
        return render(request, 'dashboard/super_admin_home.html', ctx)

    if user.effective_department:
        return _render_forbidden(
            request,
            'Super Admin Home is restricted to Super Admin accounts.',
        )

    if not user.has_admin_perm('overview.view'):
        fallback = _first_permitted_dashboard_url(user)
        if fallback and fallback != 'dashboard-overview':
            return redirect(fallback)
        return _render_forbidden(request)

    ctx = _base_context(request, 'overview')
    ctx.update(_overview_chart_context(user=user))
    return render(request, 'dashboard/overview.html', ctx)


@super_admin_required
def dashboard_super_admin_home(request):
    ctx = _base_context(request, 'super-home')
    ctx.update(_super_admin_home_context(request))
    return render(request, 'dashboard/super_admin_home.html', ctx)


SUPER_ADMIN_SECTIONS = {
    'pathways': ('super-pathways', 'Pathway Management', 'Configured career pathways, enrollment counts, and status.'),
    'growth': ('super-growth', 'Growth Analytics', 'Acquisition and conversion funnel statistics across all users.'),
    'community': ('super-community', 'Community Monitoring', 'Platform-wide community engagement and support summaries.'),
    'academic': ('super-academic', 'Academic Monitoring', 'Learning curriculum and pathway readiness progress summaries.'),
    'admissions': ('super-admissions', 'Admissions Monitoring', 'Currently supported Phase 1 admissions eligibility and readiness data.'),
    'leadership': ('super-leadership', 'Leadership & Reports', 'Executive targets, funnel leakage, and aggregate platform reports.'),
    'settings': ('super-settings', 'System Settings', 'Supported platform configuration summary and Django Admin shortcuts.'),
}


@super_admin_required
def dashboard_super_admin_section(request, section_slug):
    """
    Focused Super Admin sidebar data pages.
    Stays inside the Super Admin theme & sidebar (current_dept='') rather than
    switching into a complete department dashboard.
    """
    meta = SUPER_ADMIN_SECTIONS.get(section_slug)
    if not meta:
        raise Http404('Super Admin section not found.')

    active_key, section_title, section_subtitle = meta
    ctx = _base_context(request, active_key)
    kpis = []
    columns = []
    rows = []
    export_links = []
    create_link = None
    table_note = ''

    if section_slug == 'pathways':
        pathways = Pathway.objects.annotate(user_count=Count('users')).order_by('order')
        kpis = [
            {'label': 'Total Pathways', 'value': pathways.count(), 'cls': 'kpi-violet', 'icon': 'compass'},
            {'label': 'Active Pathways', 'value': pathways.filter(is_active=True).count(), 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
            {'label': 'Assigned Members', 'value': User.objects.filter(selected_pathway__isnull=False).count(), 'cls': 'kpi-cyan', 'icon': 'users'},
            {'label': 'Monthly Modules', 'value': JourneyMonth.objects.count(), 'cls': 'kpi-amber', 'icon': 'map'},
        ]
        create_link = {'label': '+ Add Pathway', 'url': '/admin/app/pathway/add/'}
        columns = ['Pathway', 'Subtitle', 'Enrolled Users', 'Order', 'Status']
        rows = [
            [p.title, p.subtitle or '—', p.user_count, p.order, 'Active' if p.is_active else 'Inactive']
            for p in pathways
        ]

    elif section_slug == 'growth':
        total_users = User.objects.count()
        otp_verified = User.objects.filter(is_phone_verified=True).count()
        registered = User.objects.filter(is_profile_completed=True).count()
        checkout_starts = MembershipPayment.objects.count()
        paid_members = User.objects.filter(is_member=True).count()
        pathway_selected = User.objects.filter(selected_pathway__isnull=False).count()
        assessed = UserAssessmentSubmission.objects.filter(status='completed').count()
        kpis = [
            {'label': 'Total Signups', 'value': total_users, 'cls': 'kpi-violet', 'icon': 'users'},
            {'label': 'OTP Verified', 'value': otp_verified, 'cls': 'kpi-cyan', 'icon': 'smartphone'},
            {'label': 'Checkout Starts', 'value': checkout_starts, 'cls': 'kpi-amber', 'icon': 'shopping-cart'},
            {'label': 'Paid Admissions', 'value': paid_members, 'cls': 'kpi-emerald', 'icon': 'shield-check'},
        ]
        export_links.append({'label': 'Export Users CSV', 'url': reverse('dashboard-export-users')})
        columns = ['Acquisition Stage', 'Count', 'Conversion Note']
        rows = [
            ['Phone OTP Verified', otp_verified, 'Verified mobile accounts'],
            ['Profile Completed', registered, 'Completed lead registration'],
            ['Checkout Initiated', checkout_starts, 'Payment orders created'],
            ['Paid Active Members', paid_members, 'Active Career Pass holders'],
            ['Pathway Selected', pathway_selected, 'Enrolled in a career pathway'],
            ['Assessment Completed', assessed, 'Completed initial readiness test'],
        ]

    elif section_slug == 'community':
        paid_members_qs = User.objects.filter(is_member=True)
        active_posts = CommunityPost.objects.filter(is_active=True).count()
        open_tickets = SupportTicket.objects.filter(status='open').count()
        comments_cnt = PostComment.objects.count()
        stories_cnt = CommunityStory.objects.count()
        kpis = [
            {'label': 'Paid Members', 'value': paid_members_qs.count(), 'cls': 'kpi-emerald', 'icon': 'shield-check'},
            {'label': 'Active Posts', 'value': active_posts, 'cls': 'kpi-violet', 'icon': 'message-square'},
            {'label': 'Open Support Tickets', 'value': open_tickets, 'cls': 'kpi-rose', 'icon': 'life-buoy'},
            {'label': 'Comments & Stories', 'value': f'{comments_cnt} / {stories_cnt}', 'cls': 'kpi-cyan', 'icon': 'sparkles'},
        ]
        export_links.append({'label': 'Moderation Queue', 'url': reverse('dashboard-community')})
        export_links.append({'label': 'Support Tickets', 'url': reverse('dashboard-support')})
        columns = ['Top Active Member', 'XP Points', 'Level', 'Posts', 'CVs Created']
        rows = [
            [
                u.full_name or u.formatted_phone,
                u.xp_points,
                u.level_badge,
                u.community_posts.count(),
                u.cv_documents.count(),
            ]
            for u in User.objects.order_by('-xp_points')[:20]
        ]

    elif section_slug == 'academic':
        completed_assess = UserAssessmentSubmission.objects.filter(status='completed')
        avg_ready = round(completed_assess.aggregate(a=Avg('readiness_score'))['a'] or 0)
        kpis = [
            {'label': 'Monthly Modules', 'value': JourneyMonth.objects.count(), 'cls': 'kpi-violet', 'icon': 'map'},
            {'label': 'Study Sessions', 'value': StudySession.objects.count(), 'cls': 'kpi-cyan', 'icon': 'play-circle'},
            {'label': 'Learning Tasks', 'value': JourneyTask.objects.count(), 'cls': 'kpi-amber', 'icon': 'check-square'},
            {'label': 'Avg Readiness', 'value': f'{avg_ready}%', 'cls': 'kpi-emerald', 'icon': 'award'},
        ]
        export_links.append({'label': 'Export Assessments CSV', 'url': reverse('dashboard-export-assessments')})
        columns = ['Pathway', 'Enrolled Users', 'Completed Assessments', 'Avg Readiness']
        for p in Pathway.objects.annotate(u_cnt=Count('users')).order_by('order'):
            p_sub = completed_assess.filter(pathway=p)
            p_avg = round(p_sub.aggregate(a=Avg('readiness_score'))['a'] or 0)
            rows.append([p.title, p.u_cnt, p_sub.count(), f'{p_avg}%'])

    elif section_slug == 'admissions':
        eligible_qs = User.objects.filter(is_member=True, is_assessment_completed=True).select_related('selected_pathway').order_by('-xp_points')
        completed_assess = UserAssessmentSubmission.objects.filter(status='completed')
        avg_ready = round(completed_assess.aggregate(a=Avg('readiness_score'))['a'] or 0)
        kpis = [
            {'label': 'Eligible Candidate Pool', 'value': eligible_qs.count(), 'cls': 'kpi-emerald', 'icon': 'user-check'},
            {'label': 'Completed Assessments', 'value': completed_assess.count(), 'cls': 'kpi-cyan', 'icon': 'clipboard-check'},
            {'label': 'Avg Readiness Score', 'value': f'{avg_ready}%', 'cls': 'kpi-amber', 'icon': 'award'},
            {'label': 'Exam / Cohort (Phase 3)', 'value': 'Pending (1,500 / 120)', 'cls': 'kpi-rose', 'icon': 'clock'},
        ]
        table_note = 'Exam participation (1,500 target) and 120-seat cohort admission figures are pending Phase 3 Examination & Admissions data models.'
        columns = ['Candidate', 'Career Pass', 'Pathway', 'XP Points', 'Status']
        rows = [
            [
                f"{u.full_name or 'Member'} ({u.formatted_phone})",
                u.career_pass_id or 'Active',
                u.selected_pathway.title if u.selected_pathway else 'Not Selected',
                f'{u.xp_points} XP',
                'Assessed & Eligible',
            ]
            for u in eligible_qs[:50]
        ]

    elif section_slug == 'leadership':
        now = timezone.now()
        monthly_signups = User.objects.filter(created_at__year=now.year, created_at__month=now.month).count()
        paid_members = User.objects.filter(is_member=True).count()
        agg_revenue = int(MembershipPayment.objects.filter(status='paid').aggregate(t=Sum('amount'))['t'] or 0)
        risk_count = (
            SupportTicket.objects.filter(status='open').count()
            + MembershipPayment.objects.filter(status__in=('failed', 'cancelled')).count()
            + CommunityPost.objects.filter(is_active=False).count()
        )
        kpis = [
            {'label': 'Monthly Acquisition (Target 5,000)', 'value': f'{monthly_signups} / 5,000', 'cls': 'kpi-violet', 'icon': 'trending-up'},
            {'label': 'Paid Active Members', 'value': paid_members, 'cls': 'kpi-emerald', 'icon': 'shield-check'},
            {'label': 'Aggregate Revenue', 'value': f'₹{agg_revenue}', 'cls': 'kpi-amber', 'icon': 'indian-rupee'},
            {'label': 'Operational Risk Signals', 'value': risk_count, 'cls': 'kpi-rose', 'icon': 'alert-triangle'},
        ]
        export_links.append({'label': 'Export Users CSV', 'url': reverse('dashboard-export-users')})
        export_links.append({'label': 'Export Assessments CSV', 'url': reverse('dashboard-export-assessments')})
        columns = ['Executive Target / Aggregate Metric', 'Current Value', 'Target / Scope', 'Status']
        rows = [
            [f"Monthly Acquisition ({now.strftime('%b %Y')})", monthly_signups, '5,000 / month', f"{round((monthly_signups / 5000) * 100, 1)}% of target"],
            ['Paid Active Members', paid_members, 'Platform-wide aggregate', 'Active'],
            ['Aggregate Paid Revenue', f'₹{agg_revenue}', 'Aggregate only (no raw txn rows)', 'Active'],
            ['Month 4 Entrance Exam Participants', 'Unavailable', '1,500 participants', 'Pending (Phase 3)'],
            ['Cohort Admissions (120-Seat Cap)', 'Unavailable', '120 seats', 'Pending (Phase 3)'],
        ]

    elif section_slug == 'settings':
        from django.conf import settings as dj_settings

        active_plan = MembershipPlan.objects.filter(is_active=True).first()
        kpis = [
            {'label': 'Active Membership Fee', 'value': f"₹{int(active_plan.fee_inr) if active_plan else 340}", 'cls': 'kpi-violet', 'icon': 'credit-card'},
            {'label': 'Admin Roles', 'value': AdminRole.objects.count(), 'cls': 'kpi-emerald', 'icon': 'shield'},
            {'label': 'Career Tools', 'value': CareerTool.objects.count(), 'cls': 'kpi-cyan', 'icon': 'wrench'},
            {'label': 'Help FAQs', 'value': HelpFAQ.objects.count(), 'cls': 'kpi-amber', 'icon': 'help-circle'},
        ]
        create_link = {'label': 'Open Django Admin', 'url': '/admin/'}
        columns = ['Configuration Area', 'Current Value', 'Management Path']
        rows = [
            ['Active Membership Plan', active_plan.name if active_plan else 'Default Career Pass', '/admin/app/membershipplan/'],
            ['OTP Mode', 'Demo Mode' if getattr(dj_settings, 'OTP_DEMO_MODE', False) else 'Live Provider', 'Environment (.env)'],
            ['Razorpay Mode', 'Demo Mode' if getattr(dj_settings, 'RAZORPAY_DEMO_MODE', False) else 'Live Gateway', 'Environment (.env)'],
            ['Staff & Role Presets', f"{AdminRole.objects.count()} roles configured", '/dashboard/roles/'],
            ['Audit Log Entries', f"{AuditLog.objects.count()} immutable records", '/dashboard/audit-logs/'],
        ]

    ctx.update(
        {
            'section_title': section_title,
            'section_subtitle': section_subtitle,
            'kpis': kpis,
            'columns': columns,
            'rows': rows,
            'export_links': export_links,
            'create_link': create_link,
            'filter_config': None,
            'table_note': table_note,
        }
    )
    return render(request, 'dashboard/department_section.html', ctx)


DEPT_HOME_PERMS = {
    'growth': ('overview.view', 'users.view'),
    'community': ('overview.view', 'community.view', 'users.view', 'support.view'),
    'finance': ('overview.view', 'payments.view'),
    'academic': ('overview.view', 'journey.view', 'assessments.view', 'pathways.view'),
    'admissions': ('overview.view', 'assessments.view', 'users.view'),
    'leadership': ('overview.view',),
}


def _department_overview_context(user, dept_slug: str) -> dict:
    """Builds strictly department-relevant KPIs, charts, and real DB summaries."""
    assigned_pid = (
        getattr(user, 'assigned_pathway_id', None)
        if user and not user.is_superuser
        else None
    )
    base = _overview_chart_context(dept_slug=dept_slug, user=user)
    users_qs = _scope_users_queryset(user, User.objects.filter(is_superuser=False).select_related('selected_pathway'))
    assessments_qs = _scope_assessments_queryset(user, UserAssessmentSubmission.objects.select_related('user', 'pathway'))
    payments_qs = MembershipPayment.objects.all()
    posts_qs = CommunityPost.objects.all()
    tickets_qs = SupportTicket.objects.all()
    session_prog_qs = UserSessionProgress.objects.filter(status='completed')
    task_prog_qs = UserTaskProgress.objects.filter(is_completed=True)

    if assigned_pid:
        payments_qs = payments_qs.filter(user__selected_pathway_id=assigned_pid)
        posts_qs = posts_qs.filter(author__selected_pathway_id=assigned_pid)
        tickets_qs = tickets_qs.filter(user__selected_pathway_id=assigned_pid)
        session_prog_qs = session_prog_qs.filter(user__selected_pathway_id=assigned_pid)
        task_prog_qs = task_prog_qs.filter(user__selected_pathway_id=assigned_pid)

    now = timezone.now()
    show_funnel_chart = False
    show_pathway_chart = False
    dept_kpis = []
    dept_summary_title = ''
    dept_summary_columns = []
    dept_summary_rows = []
    dept_note = ''

    if dept_slug == 'growth':
        show_funnel_chart = True
        show_pathway_chart = True
        otp_verified = users_qs.filter(is_phone_verified=True).count()
        leads_registered = users_qs.filter(is_profile_completed=True).count()
        checkout_starts = payments_qs.count()
        paid_admissions = users_qs.filter(is_member=True).count()
        pathway_selected = users_qs.filter(selected_pathway__isnull=False).count()
        dept_kpis = [
            {'label': 'Total Signups', 'value': users_qs.count(), 'cls': 'kpi-violet', 'icon': 'users'},
            {'label': 'OTP Verified', 'value': otp_verified, 'cls': 'kpi-cyan', 'icon': 'smartphone'},
            {'label': 'Leads (Registered)', 'value': leads_registered, 'cls': 'kpi-emerald', 'icon': 'user-plus'},
            {'label': 'Checkout Starts', 'value': checkout_starts, 'cls': 'kpi-amber', 'icon': 'shopping-cart'},
            {'label': 'Paid Admissions', 'value': paid_admissions, 'cls': 'kpi-rose', 'icon': 'shield-check'},
            {'label': 'Pathway Selected', 'value': pathway_selected, 'cls': 'kpi-purple', 'icon': 'compass'},
        ]

    elif dept_slug == 'community':
        show_pathway_chart = True
        paid_members_qs = users_qs.filter(is_member=True)
        paid_count = paid_members_qs.count()
        active_posts = posts_qs.filter(is_active=True).count()
        open_tickets = tickets_qs.filter(status='open').count()
        sessions_done = session_prog_qs.count()
        tasks_done = task_prog_qs.count()
        active_session_user_ids = set(session_prog_qs.values_list('user_id', flat=True))
        active_task_user_ids = set(task_prog_qs.values_list('user_id', flat=True))
        at_risk_count = sum(
            1
            for uid, is_assessed in paid_members_qs.values_list('id', 'is_assessment_completed')
            if (not is_assessed) or (uid not in active_session_user_ids and uid not in active_task_user_ids)
        )
        dept_kpis = [
            {'label': 'Paid Active Members', 'value': paid_count, 'cls': 'kpi-emerald', 'icon': 'shield-check'},
            {'label': 'Active Discussions', 'value': active_posts, 'cls': 'kpi-rose', 'icon': 'message-circle-heart'},
            {'label': 'Open Member Questions', 'value': open_tickets, 'cls': 'kpi-amber', 'icon': 'headphones'},
            {'label': 'Session Completions', 'value': sessions_done, 'cls': 'kpi-violet', 'icon': 'play-circle'},
            {'label': 'Task Completions', 'value': tasks_done, 'cls': 'kpi-cyan', 'icon': 'check-square'},
            {'label': 'At-Risk Follow-ups', 'value': at_risk_count, 'cls': 'kpi-purple', 'icon': 'bell-ring'},
        ]
        month_counts = {}
        for dt in paid_members_qs.exclude(membership_activated_at__isnull=True).values_list(
            'membership_activated_at', flat=True
        ):
            local_dt = timezone.localtime(dt)
            key = (local_dt.year, local_dt.month)
            month_counts[key] = month_counts.get(key, 0) + 1
        dept_summary_title = 'Paid Active Members by Month'
        dept_summary_columns = ['Activation Month', 'Paid Members Activated']
        dept_summary_rows = [
            [timezone.datetime(y, m, 1).strftime('%b %Y'), cnt]
            for (y, m), cnt in sorted(month_counts.items(), reverse=True)[:6]
        ]

    elif dept_slug == 'finance':
        all_payments = payments_qs
        paid_qs = all_payments.filter(status='paid')
        failed_count = all_payments.filter(status='failed').count()
        pending_count = all_payments.filter(status='created').count()
        cancelled_count = all_payments.filter(status='cancelled').count()
        collected_rev = int(paid_qs.aggregate(t=Sum('amount'))['t'] or 0)
        dept_kpis = [
            {'label': 'Total Payment Records', 'value': all_payments.count(), 'cls': 'kpi-violet', 'icon': 'file-text'},
            {'label': 'Successful Payments', 'value': paid_qs.count(), 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
            {'label': 'Failed Payments', 'value': failed_count, 'cls': 'kpi-rose', 'icon': 'alert-triangle'},
            {'label': 'Pending Payments', 'value': pending_count, 'cls': 'kpi-amber', 'icon': 'clock'},
            {'label': 'Cancelled Orders', 'value': cancelled_count, 'cls': 'kpi-cyan', 'icon': 'x-circle'},
            {'label': 'Collected Revenue', 'value': f'₹{collected_rev}', 'cls': 'kpi-purple', 'icon': 'indian-rupee'},
        ]
        pay_buckets = {}
        for created_dt, st, amt in all_payments.values_list('created_at', 'status', 'amount'):
            local_dt = timezone.localtime(created_dt)
            key = (local_dt.year, local_dt.month)
            bucket = pay_buckets.setdefault(key, {'total': 0, 'paid': 0, 'failed_pending': 0, 'revenue': 0})
            bucket['total'] += 1
            if st == 'paid':
                bucket['paid'] += 1
                bucket['revenue'] += int(amt or 0)
            else:
                bucket['failed_pending'] += 1
        dept_summary_title = 'Month-Wise Payment Summary'
        dept_summary_columns = ['Month', 'Total Records', 'Successful', 'Pending / Failed / Cancelled', 'Collected (INR)']
        dept_summary_rows = [
            [
                timezone.datetime(y, m, 1).strftime('%b %Y'),
                b['total'],
                b['paid'],
                b['failed_pending'],
                f"₹{b['revenue']}",
            ]
            for (y, m), b in sorted(pay_buckets.items(), reverse=True)[:6]
        ]

    elif dept_slug == 'academic':
        show_pathway_chart = True
        pathways_qs = Pathway.objects.all()
        months_qs = JourneyMonth.objects.all()
        sessions_qs = StudySession.objects.all()
        tasks_qs = JourneyTask.objects.all()
        if assigned_pid:
            pathways_qs = pathways_qs.filter(pk=assigned_pid)
            # Include assigned pathway curriculum AND legitimate shared/general curriculum (pathway__isnull=True)
            months_qs = months_qs.filter(Q(pathway_id=assigned_pid) | Q(pathway__isnull=True))
            sessions_qs = sessions_qs.filter(Q(journey_month__pathway_id=assigned_pid) | Q(journey_month__pathway__isnull=True))
            tasks_qs = tasks_qs.filter(Q(journey_month__pathway_id=assigned_pid) | Q(journey_month__pathway__isnull=True))
        completed_assess = assessments_qs.filter(status='completed')
        avg_ready = round(completed_assess.aggregate(a=Avg('readiness_score'))['a'] or 0)
        dept_kpis = [
            {'label': 'Configured Pathways', 'value': pathways_qs.count(), 'cls': 'kpi-violet', 'icon': 'compass'},
            {'label': 'Monthly Modules', 'value': months_qs.count(), 'cls': 'kpi-cyan', 'icon': 'map'},
            {'label': 'Study Sessions', 'value': sessions_qs.count(), 'cls': 'kpi-emerald', 'icon': 'play-circle'},
            {'label': 'Learning Tasks', 'value': tasks_qs.count(), 'cls': 'kpi-amber', 'icon': 'check-square'},
            {'label': 'Assessments Done', 'value': completed_assess.count(), 'cls': 'kpi-rose', 'icon': 'clipboard-check'},
            {'label': 'Avg Readiness', 'value': f'{avg_ready}%', 'cls': 'kpi-purple', 'icon': 'award'},
        ]

    elif dept_slug == 'admissions':
        show_pathway_chart = True
        eligible_pool = users_qs.filter(is_member=True, is_assessment_completed=True).count()
        active_members = users_qs.filter(is_member=True).count()
        completed_assess = assessments_qs.filter(status='completed')
        avg_ready = round(completed_assess.aggregate(a=Avg('readiness_score'))['a'] or 0)
        dept_kpis = [
            {'label': 'Eligible Candidate Pool', 'value': eligible_pool, 'cls': 'kpi-emerald', 'icon': 'user-check'},
            {'label': 'Active Members', 'value': active_members, 'cls': 'kpi-violet', 'icon': 'users'},
            {'label': 'Completed Assessments', 'value': completed_assess.count(), 'cls': 'kpi-cyan', 'icon': 'clipboard-check'},
            {'label': 'Avg Readiness Score', 'value': f'{avg_ready}%', 'cls': 'kpi-amber', 'icon': 'award'},
            {'label': 'Exam Participants (Phase 3)', 'value': '0 / 1,500', 'cls': 'kpi-rose', 'icon': 'clock'},
            {'label': 'Cohort Admissions (Phase 3)', 'value': '0 / 120', 'cls': 'kpi-purple', 'icon': 'graduation-cap'},
        ]
        dept_note = ''

    elif dept_slug == 'leadership':
        show_funnel_chart = True
        show_pathway_chart = True
        monthly_signups = users_qs.filter(created_at__year=now.year, created_at__month=now.month).count()
        paid_members = users_qs.filter(is_member=True).count()
        agg_revenue = int(payments_qs.filter(status='paid').aggregate(t=Sum('amount'))['t'] or 0)
        risk_count = (
            tickets_qs.filter(status='open').count()
            + payments_qs.filter(status__in=('failed', 'cancelled')).count()
            + posts_qs.filter(is_active=False).count()
        )
        dept_kpis = [
            {'label': 'Monthly Acquisition (Target 5,000)', 'value': f'{monthly_signups} / 5,000', 'cls': 'kpi-violet', 'icon': 'trending-up'},
            {'label': 'Paid Active Members', 'value': paid_members, 'cls': 'kpi-emerald', 'icon': 'shield-check'},
            {'label': 'Aggregate Revenue', 'value': f'₹{agg_revenue}', 'cls': 'kpi-amber', 'icon': 'indian-rupee'},
            {'label': 'Month 4 Exam Target (1,500)', 'value': 'Pending (Phase 3)', 'cls': 'kpi-cyan', 'icon': 'clock'},
            {'label': 'Cohort Admissions Target (120)', 'value': 'Pending (Phase 3)', 'cls': 'kpi-rose', 'icon': 'award'},
            {'label': 'Operational Risk Signals', 'value': risk_count, 'cls': 'kpi-purple', 'icon': 'alert-triangle'},
        ]
        dept_summary_title = 'SyNentry Phase 1 Executive Target Tracking'
        dept_summary_columns = ['Target Metric', 'Actual', 'Target', 'Status']
        dept_summary_rows = [
            [
                f"Monthly Acquisition ({now.strftime('%b %Y')})",
                monthly_signups,
                '5,000 / month',
                f"{round((monthly_signups / 5000) * 100, 1)}% of monthly target",
            ],
            [
                'Month 4 Entrance Exam Participants',
                'Unavailable',
                '1,500 participants',
                'Pending Phase 3 Exam module (not inferred from readiness scores)',
            ],
            [
                'Cohort Admissions (120-Seat Cap)',
                'Unavailable',
                '120 seats',
                'Pending Phase 3 Admissions & Offer Acceptance module',
            ],
        ]

    dept_copy_map = {
        'growth': {
            'welcome_heading': 'Welcome to Growth & Acquisition',
            'page_title': 'Growth & Acquisition Dashboard | SyNentry',
            'intro': 'Track lead signups, OTP verification, profile completion, checkout starts, and Career Pass conversions.',
            'funnel_title': 'Acquisition & Conversion Funnel',
            'pathway_title': 'Enrollments by Pathway',
            'empty_msg': 'No acquisition records available yet.',
        },
        'community': {
            'welcome_heading': 'Welcome to Community Operations',
            'page_title': 'Community Operations Dashboard | SyNentry',
            'intro': 'Monitor active paid members, community discussions, learning completions, open questions, and at-risk follow-ups.',
            'funnel_title': 'Member Engagement Funnel',
            'pathway_title': 'Active Members by Pathway',
            'empty_msg': 'No monthly member activations recorded yet.',
        },
        'finance': {
            'welcome_heading': 'Welcome to Payments & Finance',
            'page_title': 'Payments & Finance Dashboard | SyNentry',
            'intro': 'Monitor Career Pass collections, successful vs. failed/pending orders, authorised receipts, and reconciliation status.',
            'funnel_title': 'Checkout & Payment Funnel',
            'pathway_title': 'Paid Members by Pathway',
            'empty_msg': 'No payment transactions recorded yet.',
        },
        'academic': {
            'welcome_heading': 'Welcome to Academic & Pathway',
            'page_title': 'Academic & Pathway Dashboard | SyNentry',
            'intro': 'Manage career pathways, 6-month curriculum modules, study sessions, learning tasks, and assessment readiness.',
            'funnel_title': 'Curriculum Completion Funnel',
            'pathway_title': 'Learners Across Pathways',
            'empty_msg': 'No curriculum or assessment summary records available yet.',
        },
        'admissions': {
            'welcome_heading': 'Welcome to Entrance & Admissions',
            'page_title': 'Entrance & Admissions Dashboard | SyNentry',
            'intro': 'Track assessment-completed eligible candidates, readiness benchmarks, and Phase 3 entrance examination milestones.',
            'funnel_title': 'Candidate Eligibility Funnel',
            'pathway_title': 'Eligible Candidates by Pathway',
            'empty_msg': 'No eligible candidate records available yet.',
        },
        'leadership': {
            'welcome_heading': 'Welcome to Leadership Dashboard',
            'page_title': 'Leadership Dashboard | SyNentry',
            'intro': 'Executive view of Phase 1 acquisition targets, aggregate revenue, member retention, and operational risk signals.',
            'funnel_title': 'Platform Conversion & Leakage Funnel',
            'pathway_title': 'Executive Pathway Distribution',
            'empty_msg': 'No executive target tracking rows available yet.',
        },
    }
    copy_cfg = dept_copy_map.get(dept_slug, {})

    base.update(
        {
            'dept_kpis': dept_kpis,
            'show_funnel_chart': show_funnel_chart,
            'show_pathway_chart': show_pathway_chart,
            'dept_summary_title': dept_summary_title,
            'dept_summary_columns': dept_summary_columns,
            'dept_summary_rows': dept_summary_rows,
            'dept_note': dept_note,
            'dept_welcome_heading': copy_cfg.get('welcome_heading', ''),
            'dept_page_title': copy_cfg.get('page_title', ''),
            'dept_intro': copy_cfg.get('intro', ''),
            'funnel_chart_title': copy_cfg.get('funnel_title', 'Onboarding Funnel'),
            'pathway_chart_title': copy_cfg.get('pathway_title', 'Pathway Distribution'),
            'dept_empty_message': copy_cfg.get('empty_msg', 'No data available yet.'),
        }
    )
    return base


@never_cache
def dashboard_department_home(request, dept_slug):
    user = request.user
    if not _is_valid_admin_session(user):
        return redirect(f"/dashboard/login/?next={request.get_full_path()}")
    if dept_slug not in VALID_DEPARTMENTS:
        raise Http404('Department dashboard not found.')
    if not user.can_access_department(dept_slug):
        return _render_forbidden(
            request,
            f"You are not authorized to access the {DEPARTMENT_LABELS.get(dept_slug, dept_slug)} dashboard.",
        )
    allowed_perms = DEPT_HOME_PERMS.get(dept_slug, ('overview.view',))
    if not user.is_superuser and not any(user.has_admin_perm(p) for p in allowed_perms):
        return _render_forbidden(request)

    ctx = _base_context(request, f'{dept_slug}-overview', dept_override=dept_slug)
    ctx.update(_department_overview_context(user, dept_slug))
    return render(request, 'dashboard/overview.html', ctx)


DEPT_SECTION_RULES = {
    ('growth', 'analytics'): ('growth-analytics', 'Conversion Analytics', ('overview.view', 'users.view')),
    ('growth', 'reports'): ('growth-reports', 'Growth & Lead Reports', ('users.export',)),
    ('community', 'sessions'): ('community-sessions', 'Study Sessions', ('journey.view', 'community.view')),
    ('community', 'tasks'): ('community-tasks', 'Member Tasks', ('journey.view', 'community.view')),
    ('community', 'engagement'): ('community-engagement', 'Engagement Monitoring', ('community.view',)),
    ('community', 'follow-ups'): ('community-follow-ups', 'At-Risk Engagement & Follow-Up Queue', ('community.view', 'users.view')),
    ('finance', 'member-payments'): ('finance-member-payments', 'Member Payments', ('payments.view',)),
    ('finance', 'receipts'): ('finance-receipts', 'Authorised Payment Receipts', ('payments.view',)),
    ('finance', 'reconciliation'): ('finance-reconciliation', 'Payment Reconciliation & Exceptions', ('payments.view',)),
    ('finance', 'reports'): ('finance-reports', 'Finance Reports', ('payments.export',)),
    ('academic', 'pathways'): ('academic-pathways', 'Pathways Management', ('pathways.view', 'assessments.view', 'journey.view')),
    ('academic', 'progress'): ('academic-progress', 'Feedback & Progress Reports', ('assessments.view', 'assessments.export')),
    ('admissions', 'eligible'): ('admissions-eligible', 'Eligible Candidates', ('assessments.view', 'users.view')),
    ('leadership', 'acquisition'): ('leadership-acquisition', 'Acquisition KPIs', ('overview.view', 'users.view')),
    ('leadership', 'revenue'): ('leadership-revenue', 'Aggregate Revenue Reports', ('overview.view',)),
    ('leadership', 'performance'): ('leadership-performance', 'Member Retention & Pathways', ('assessments.view', 'journey.view', 'overview.view')),
    ('leadership', 'funnel-leakage'): ('leadership-funnel-leakage', 'Funnel Conversion & Leakage', ('overview.view',)),
    ('leadership', 'risks'): ('leadership-risks', 'Operational Risks', ('overview.view', 'community.view')),
    ('leadership', 'reports'): ('leadership-reports', 'Management Reports', ('users.export', 'assessments.export')),
}


@never_cache
def dashboard_department_section(request, dept_slug, section_slug):
    user = request.user
    if not _is_valid_admin_session(user):
        return redirect(f"/dashboard/login/?next={request.get_full_path()}")

    rule = DEPT_SECTION_RULES.get((dept_slug, section_slug))
    if not rule:
        raise Http404('Dashboard section not found.')

    active_key, section_title, required_perms = rule
    if not user.can_access_department(dept_slug):
        return _render_forbidden(
            request,
            f"You are not authorized to access the {DEPARTMENT_LABELS.get(dept_slug, dept_slug)} dashboard.",
        )
    if not user.is_superuser and not any(user.has_admin_perm(p) for p in required_perms):
        return _render_forbidden(request)

    ctx = _base_context(request, active_key, dept_override=dept_slug)
    kpis = []
    columns = []
    rows = []
    export_links = []
    create_link = None
    filter_config = None
    table_note = ''
    section_subtitle = DEPARTMENT_META_BY_SLUG[dept_slug]['subtitle']

    users_qs = _scope_users_queryset(user, User.objects.filter(is_superuser=False).select_related('selected_pathway'))
    assessments_qs = _scope_assessments_queryset(user, UserAssessmentSubmission.objects.select_related('user', 'pathway'))

    if (dept_slug, section_slug) == ('growth', 'analytics'):
        otp_total = OTPVerification.objects.count()
        otp_verified = OTPVerification.objects.filter(is_verified=True).count()
        registered = users_qs.filter(is_profile_completed=True).count()
        paid_members = users_qs.filter(is_member=True).count()
        kpis = [
            {'label': 'OTP Requests', 'value': otp_total, 'cls': 'kpi-violet', 'icon': 'smartphone'},
            {'label': 'OTP Verified', 'value': otp_verified, 'cls': 'kpi-cyan', 'icon': 'check-circle-2'},
            {'label': 'Completed Profiles', 'value': registered, 'cls': 'kpi-emerald', 'icon': 'user-check'},
            {'label': 'Paid Members', 'value': paid_members, 'cls': 'kpi-amber', 'icon': 'shield-check'},
        ]
        columns = ['Stage', 'Count', 'Conversion Note']
        rows = [
            ['Phone OTP Verified', users_qs.filter(is_phone_verified=True).count(), 'Verified phone accounts'],
            ['Profile Registered', registered, 'Completed registration details'],
            ['Career Pass Paid', paid_members, 'Active Career Pass holders'],
            ['Pathway Selected', users_qs.filter(selected_pathway__isnull=False).count(), 'Enrolled in a pathway'],
            ['Assessment Completed', assessments_qs.filter(status='completed').count(), 'Completed initial assessment'],
        ]

    elif (dept_slug, section_slug) in (('growth', 'reports'), ('finance', 'reports'), ('leadership', 'reports')):
        if user.has_admin_perm('users.export'):
            export_links.append({'label': 'Export Users CSV', 'url': f"{reverse('dashboard-export-users')}?dept={dept_slug}"})
            if dept_slug == 'growth':
                export_links.append({'label': 'Export Pending Leads CSV', 'url': f"{reverse('dashboard-export-users')}?dept={dept_slug}&status=pending"})
        if dept_slug == 'finance' and user.has_admin_perm('payments.export'):
            export_links.append({'label': 'Export Payments CSV', 'url': f"{reverse('dashboard-export-payments')}?dept={dept_slug}"})
        if dept_slug == 'leadership' and user.has_admin_perm('assessments.export'):
            export_links.append({'label': 'Export Assessments CSV', 'url': f"{reverse('dashboard-export-assessments')}?dept={dept_slug}"})
        columns = ['Dataset', 'Records Count']
        if dept_slug == 'growth':
            rows = [['Registered Users', users_qs.count()], ['Pending Leads', users_qs.filter(is_member=False).count()]]
        elif dept_slug == 'finance':
            rows = [['All Transactions', MembershipPayment.objects.count()], ['Paid Transactions', MembershipPayment.objects.filter(status='paid').count()]]
        else:
            rows = [
                ['Users & Members', User.objects.filter(is_superuser=False).count()],
                ['Assessment Submissions', UserAssessmentSubmission.objects.count()],
            ]

    elif (dept_slug, section_slug) == ('community', 'sessions'):
        sessions = StudySession.objects.select_related('journey_month').order_by('journey_month__month_number', 'session_number')
        if not user.is_superuser and user.assigned_pathway_id:
            sessions = sessions.filter(Q(journey_month__pathway_id=user.assigned_pathway_id) | Q(journey_month__pathway__isnull=True))
        kpis = [
            {'label': 'Total Sessions', 'value': sessions.count(), 'cls': 'kpi-violet', 'icon': 'play-circle'},
            {'label': 'Completed Progress', 'value': UserSessionProgress.objects.filter(status='completed').count(), 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
        ]
        if user.has_admin_perm('journey.create'):
            create_link = {'label': '+ Add Session', 'url': '/admin/app/studysession/add/'}
        columns = ['Month', 'Session', 'Duration', 'XP', 'Status']
        rows = [
            [
                f"Month {s.journey_month.month_number}",
                s.title,
                f"{s.duration_minutes} min",
                f"+{s.xp_reward} XP",
                'Active' if s.is_active else 'Hidden',
            ]
            for s in sessions[:50]
        ]

    elif (dept_slug, section_slug) == ('community', 'tasks'):
        tasks = JourneyTask.objects.select_related('journey_month').order_by('journey_month__month_number', 'order')
        if not user.is_superuser and user.assigned_pathway_id:
            tasks = tasks.filter(Q(journey_month__pathway_id=user.assigned_pathway_id) | Q(journey_month__pathway__isnull=True))
        kpis = [
            {'label': 'Total Tasks', 'value': tasks.count(), 'cls': 'kpi-amber', 'icon': 'check-square'},
            {'label': 'Member Completions', 'value': UserTaskProgress.objects.filter(is_completed=True).count(), 'cls': 'kpi-emerald', 'icon': 'award'},
        ]
        if user.has_admin_perm('journey.create'):
            create_link = {'label': '+ Add Task', 'url': '/admin/app/journeytask/add/'}
        columns = ['Month', 'Task', 'XP Reward', 'Completions', 'Status']
        rows = [
            [
                f"Month {t.journey_month.month_number}",
                t.title,
                f"+{t.xp_reward} XP",
                t.user_progress.filter(is_completed=True).count(),
                'Active' if t.is_active else 'Hidden',
            ]
            for t in tasks[:50]
        ]

    elif (dept_slug, section_slug) == ('community', 'engagement'):
        kpis = [
            {'label': 'Active Posts', 'value': CommunityPost.objects.filter(is_active=True).count(), 'cls': 'kpi-violet', 'icon': 'message-square'},
            {'label': 'Comments', 'value': PostComment.objects.count(), 'cls': 'kpi-cyan', 'icon': 'message-circle'},
            {'label': 'Stories', 'value': CommunityStory.objects.count(), 'cls': 'kpi-amber', 'icon': 'sparkles'},
            {'label': 'Follow Connections', 'value': UserFollow.objects.count(), 'cls': 'kpi-emerald', 'icon': 'users'},
        ]
        columns = ['Member', 'XP', 'Level', 'Posts', 'CVs Created']
        top_members = users_qs.order_by('-xp_points')[:20]
        rows = [
            [
                u.full_name or u.formatted_phone,
                u.xp_points,
                u.level_badge,
                u.community_posts.count(),
                u.cv_documents.count(),
            ]
            for u in top_members
        ]

    elif (dept_slug, section_slug) == ('community', 'follow-ups'):
        paid_members_qs = users_qs.filter(is_member=True)
        member_flags = list(paid_members_qs.values_list('id', 'is_assessment_completed'))
        completed_session_uids = set(
            UserSessionProgress.objects.filter(status='completed', user__in=paid_members_qs).values_list('user_id', flat=True)
        )
        completed_task_uids = set(
            UserTaskProgress.objects.filter(is_completed=True, user__in=paid_members_qs).values_list('user_id', flat=True)
        )
        open_ticket_uids = set(
            SupportTicket.objects.filter(status='open', user__in=paid_members_qs).values_list('user_id', flat=True)
        )

        not_assessed_ids = {uid for uid, assessed in member_flags if not assessed}
        no_learning_ids = {
            uid for uid, _ in member_flags
            if uid not in completed_session_uids and uid not in completed_task_uids
        }
        open_q_ids = {uid for uid, _ in member_flags if uid in open_ticket_uids}
        at_risk_ids = not_assessed_ids | no_learning_ids | open_q_ids

        signal_filter = request.GET.get('signal', 'all').strip()
        if signal_filter not in ('all', 'not_assessed', 'no_learning', 'open_support'):
            signal_filter = 'all'
        search_q = request.GET.get('q', '').strip()

        if signal_filter == 'not_assessed':
            target_ids = not_assessed_ids
        elif signal_filter == 'no_learning':
            target_ids = no_learning_ids
        elif signal_filter == 'open_support':
            target_ids = open_q_ids
        else:
            target_ids = at_risk_ids

        filtered_qs = paid_members_qs.filter(id__in=target_ids)
        if search_q:
            filtered_qs = filtered_qs.filter(
                Q(full_name__icontains=search_q)
                | Q(phone_number__icontains=search_q)
                | Q(career_pass_id__icontains=search_q)
                | Q(place__icontains=search_q)
            )

        filtered_total = filtered_qs.count()
        displayed_members = list(filtered_qs.order_by('-membership_activated_at', '-created_at')[:100])

        queue_rows = []
        for m in displayed_members:
            signals = []
            if m.id in not_assessed_ids:
                signals.append('Initial Assessment Incomplete')
            if m.id in no_learning_ids:
                signals.append('0 Sessions & 0 Tasks Completed')
            if m.id in open_q_ids:
                signals.append('Open Support Ticket')
            queue_rows.append(
                [
                    f"{m.full_name or 'Member'} ({m.formatted_phone})",
                    m.selected_pathway.title if m.selected_pathway else 'Not Selected',
                    m.career_pass_id or 'Active',
                    ' · '.join(signals),
                    f"{m.xp_points} XP",
                ]
            )

        kpis = [
            {'label': 'At-Risk Members in Queue', 'value': len(at_risk_ids), 'cls': 'kpi-rose', 'icon': 'bell-ring'},
            {'label': 'Pending Assessment', 'value': len(not_assessed_ids), 'cls': 'kpi-amber', 'icon': 'clipboard-check'},
            {'label': 'Zero Learning Activity', 'value': len(no_learning_ids), 'cls': 'kpi-violet', 'icon': 'activity'},
            {'label': 'Open Support Questions', 'value': len(open_q_ids), 'cls': 'kpi-cyan', 'icon': 'life-buoy'},
        ]
        columns = ['Member', 'Pathway', 'Career Pass', 'At-Risk Signals', 'Progress']
        rows = queue_rows
        filter_config = {
            'search_q': search_q,
            'search_placeholder': 'Search member name, phone, Career Pass ID, or place...',
            'signal_filter': signal_filter,
            'signal_options': [
                ('all', 'All'),
                ('not_assessed', 'Not Assessed'),
                ('no_learning', 'No Learning Activity'),
                ('open_support', 'Open Support'),
            ],
        }
        table_note = f"Showing {len(rows)} of {filtered_total} matching at-risk members (display cap: 100)."

    elif (dept_slug, section_slug) == ('finance', 'receipts'):
        paid_txns = MembershipPayment.objects.filter(status='paid').select_related('user', 'plan').order_by('-paid_at', '-created_at')
        total_rev = int(paid_txns.aggregate(t=Sum('amount'))['t'] or 0)
        kpis = [
            {'label': 'Issued Receipts', 'value': paid_txns.count(), 'cls': 'kpi-emerald', 'icon': 'receipt'},
            {'label': 'Receipted Revenue', 'value': f'₹{total_rev}', 'cls': 'kpi-amber', 'icon': 'indian-rupee'},
        ]
        if user.has_admin_perm('payments.export'):
            export_links.append({'label': 'Export Paid Receipts CSV', 'url': f"{reverse('dashboard-export-payments')}?dept=finance&status=paid"})
        columns = ['Receipt Ref', 'Member', 'Career Pass', 'Amount', 'Method', 'Paid At']
        rows = [
            [
                f"SYN-RCPT-{p.id:05d}",
                f"{p.user.full_name or 'User'} ({p.user.formatted_phone})",
                p.user.career_pass_id or '—',
                f"₹{p.amount}",
                (p.payment_method or 'unspecified').upper(),
                p.paid_at.strftime('%d %b %Y, %I:%M %p') if p.paid_at else '—',
            ]
            for p in paid_txns[:80]
        ]

    elif (dept_slug, section_slug) == ('finance', 'reconciliation'):
        paid_unactivated_qs = (
            MembershipPayment.objects.filter(status='paid', user__is_member=False)
            .select_related('user')
            .order_by('-created_at')
        )
        paid_unactivated_total = paid_unactivated_qs.count()
        paid_unactivated = list(paid_unactivated_qs[:50])

        paid_user_ids_qs = MembershipPayment.objects.filter(status='paid').values_list('user_id', flat=True)
        members_without_paid_txn_qs = (
            User.objects.filter(is_member=True)
            .exclude(id__in=paid_user_ids_qs)
            .order_by('-membership_activated_at')
        )
        members_without_paid_txn_total = members_without_paid_txn_qs.count()
        members_without_paid_txn = list(members_without_paid_txn_qs[:50])

        exception_txns_qs = (
            MembershipPayment.objects.filter(status__in=('failed', 'cancelled', 'created'))
            .select_related('user')
            .order_by('-created_at')
        )
        exception_txns_total = exception_txns_qs.count()
        exception_txns = list(exception_txns_qs[:50])

        reconciled_total = User.objects.filter(is_member=True, id__in=paid_user_ids_qs).count()
        kpis = [
            {'label': 'Paid But Not Activated', 'value': paid_unactivated_total, 'cls': 'kpi-rose', 'icon': 'alert-triangle'},
            {'label': 'Active Without Paid Txn', 'value': members_without_paid_txn_total, 'cls': 'kpi-amber', 'icon': 'scale'},
            {'label': 'Pending / Failed / Cancelled', 'value': exception_txns_total, 'cls': 'kpi-violet', 'icon': 'clock'},
            {'label': 'Reconciled Paid Members', 'value': reconciled_total, 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
        ]
        columns = ['Exception Type', 'Member', 'Reference', 'Amount', 'Status / Note']
        rows = []
        for p in paid_unactivated:
            rows.append(['Paid — Member Inactive', f"{p.user.full_name or 'User'} ({p.user.formatted_phone})", p.razorpay_order_id, f"₹{p.amount}", 'Verify Career Pass activation'])
        for u in members_without_paid_txn:
            rows.append(['Active Member — No Paid Txn', f"{u.full_name or 'User'} ({u.formatted_phone})", u.career_pass_id or '—', '—', 'Manual activation or unlinked order'])
        for p in exception_txns:
            rows.append([f'Payment {p.status.title()}', f"{p.user.full_name or 'User'} ({p.user.formatted_phone})", p.razorpay_order_id, f"₹{p.amount}", p.failure_reason or p.status.title()])
        total_exceptions = paid_unactivated_total + members_without_paid_txn_total + exception_txns_total
        table_note = f"Showing {len(rows)} displayed rows (up to 50 per category) out of {total_exceptions} total reconciliation exceptions."

    elif (dept_slug, section_slug) == ('finance', 'member-payments'):
        paid_txns = MembershipPayment.objects.filter(status='paid').select_related('user', 'plan').order_by('-paid_at', '-created_at')
        total_rev = int(paid_txns.aggregate(t=Sum('amount'))['t'] or 0)
        plan = MembershipPlan.objects.filter(is_active=True).first()
        kpis = [
            {'label': 'Active Plan Fee', 'value': f"₹{int(plan.fee_inr) if plan else 340}", 'cls': 'kpi-violet', 'icon': 'credit-card'},
            {'label': 'Paid Transactions', 'value': paid_txns.count(), 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
            {'label': 'Collected Total', 'value': f"₹{total_rev}", 'cls': 'kpi-amber', 'icon': 'indian-rupee'},
        ]
        if user.has_admin_perm('payments.export'):
            export_links.append({'label': 'Export Paid Payments CSV', 'url': f"{reverse('dashboard-export-payments')}?dept=finance&status=paid"})
        columns = ['Member', 'Career Pass ID', 'Amount', 'Method', 'Paid At']
        rows = [
            [
                f"{p.user.full_name or 'User'} ({p.user.formatted_phone})",
                p.user.career_pass_id or '—',
                f"₹{p.amount}",
                p.payment_method.upper() if p.payment_method else '—',
                p.paid_at.strftime('%d %b %Y, %I:%M %p') if p.paid_at else '—',
            ]
            for p in paid_txns[:60]
        ]

    elif (dept_slug, section_slug) == ('academic', 'pathways'):
        pathways = Pathway.objects.annotate(user_count=Count('users')).order_by('order')
        if not user.is_superuser and user.assigned_pathway_id:
            pathways = pathways.filter(pk=user.assigned_pathway_id)
        kpis = [
            {'label': 'Configured Pathways', 'value': pathways.count(), 'cls': 'kpi-violet', 'icon': 'compass'},
            {'label': 'Active Pathways', 'value': pathways.filter(is_active=True).count(), 'cls': 'kpi-emerald', 'icon': 'check-circle-2'},
        ]
        if user.has_admin_perm('pathways.create'):
            create_link = {'label': '+ Add Pathway', 'url': '/admin/app/pathway/add/'}
        columns = ['Sequence', 'Pathway', 'Enrolled Members', 'Status']
        rows = [
            [p.order, p.title, p.user_count, 'Active' if p.is_active else 'Inactive']
            for p in pathways
        ]

    elif (dept_slug, section_slug) in (('academic', 'progress'), ('admissions', 'eligible')):
        completed = assessments_qs.filter(status='completed').order_by('-readiness_score', '-completed_at')
        avg_score = round(completed.aggregate(a=Avg('readiness_score'))['a'] or 0)
        eligible_qs = completed.filter(user__is_member=True, readiness_score__gte=60)
        kpis = [
            {'label': 'Completed Assessments', 'value': completed.count(), 'cls': 'kpi-cyan', 'icon': 'clipboard-check'},
            {'label': 'Average Readiness', 'value': f'{avg_score}%', 'cls': 'kpi-violet', 'icon': 'award'},
            {'label': 'Ready Members (>=60%)', 'value': eligible_qs.count(), 'cls': 'kpi-emerald', 'icon': 'user-check'},
        ]
        if user.has_admin_perm('assessments.export'):
            export_links.append({'label': 'Export Assessments CSV', 'url': f"{reverse('dashboard-export-assessments')}?dept={dept_slug}"})
        target_rows = eligible_qs if section_slug == 'eligible' else completed
        columns = ['Member', 'Career Pass', 'Pathway', 'Readiness Score', 'Completed At']
        rows = [
            [
                f"{s.user.full_name or 'User'} ({s.user.formatted_phone})",
                s.user.career_pass_id or 'Pending',
                s.pathway.title if s.pathway else 'General',
                f"{s.readiness_score}%",
                s.completed_at.strftime('%d %b %Y') if s.completed_at else '—',
            ]
            for s in target_rows[:60]
        ]

    elif (dept_slug, section_slug) == ('leadership', 'acquisition'):
        total = User.objects.count()
        verified = User.objects.filter(is_phone_verified=True).count()
        completed_profile = User.objects.filter(is_profile_completed=True).count()
        members = User.objects.filter(is_member=True).count()
        kpis = [
            {'label': 'Total Signups', 'value': total, 'cls': 'kpi-violet', 'icon': 'users'},
            {'label': 'Phone Verified', 'value': verified, 'cls': 'kpi-cyan', 'icon': 'check-circle-2'},
            {'label': 'Profile Completed', 'value': completed_profile, 'cls': 'kpi-amber', 'icon': 'user-plus'},
            {'label': 'Paid Members', 'value': members, 'cls': 'kpi-emerald', 'icon': 'shield-check'},
        ]
        columns = ['Funnel Metric', 'Users', 'Share of Total']
        denom = total or 1
        rows = [
            ['OTP Verified', verified, f'{round((verified / denom) * 100)}%'],
            ['Profile Completed', completed_profile, f'{round((completed_profile / denom) * 100)}%'],
            ['Membership Activated', members, f'{round((members / denom) * 100)}%'],
        ]

    elif (dept_slug, section_slug) == ('leadership', 'revenue'):
        paid = MembershipPayment.objects.filter(status='paid')
        failed = MembershipPayment.objects.filter(status='failed').count()
        cancelled = MembershipPayment.objects.filter(status='cancelled').count()
        rev = int(paid.aggregate(t=Sum('amount'))['t'] or 0)
        kpis = [
            {'label': 'Total Collected (Aggregate)', 'value': f'₹{rev}', 'cls': 'kpi-emerald', 'icon': 'indian-rupee'},
            {'label': 'Paid Orders', 'value': paid.count(), 'cls': 'kpi-violet', 'icon': 'check-circle-2'},
            {'label': 'Cancelled', 'value': cancelled, 'cls': 'kpi-rose', 'icon': 'x-circle'},
            {'label': 'Failed', 'value': failed, 'cls': 'kpi-amber', 'icon': 'alert-triangle'},
        ]
        columns = ['Payment Method', 'Paid Orders', 'Aggregate Revenue']
        method_rows = paid.values('payment_method').annotate(c=Count('id'), s=Sum('amount')).order_by('-c')
        rows = [
            [(r['payment_method'] or 'unspecified').upper(), r['c'], f"₹{int(r['s'] or 0)}"]
            for r in method_rows
        ]

    elif (dept_slug, section_slug) == ('leadership', 'performance'):
        pathways = Pathway.objects.annotate(user_count=Count('users')).order_by('order')
        paid_total = User.objects.filter(is_member=True).count()
        engaged_paid_ids = set(
            UserSessionProgress.objects.filter(user__is_member=True, status='completed').values_list('user_id', flat=True)
        ) | set(
            UserTaskProgress.objects.filter(user__is_member=True, is_completed=True).values_list('user_id', flat=True)
        )
        paid_retention_pct = round((len(engaged_paid_ids) / paid_total) * 100) if paid_total else 0
        kpis = [
            {'label': 'Paid Active Engagement', 'value': f'{paid_retention_pct}%', 'cls': 'kpi-emerald', 'icon': 'activity'},
            {'label': 'Session Completions', 'value': UserSessionProgress.objects.filter(status='completed').count(), 'cls': 'kpi-violet', 'icon': 'play-circle'},
            {'label': 'Task Completions', 'value': UserTaskProgress.objects.filter(is_completed=True).count(), 'cls': 'kpi-amber', 'icon': 'check-square'},
            {'label': 'AI Verified CVs', 'value': UserCVDocument.objects.filter(is_ai_verified=True).count(), 'cls': 'kpi-cyan', 'icon': 'file-text'},
        ]
        columns = ['Pathway', 'Enrolled Users', 'Completed Assessments', 'Avg Readiness']
        for p in pathways:
            subs = UserAssessmentSubmission.objects.filter(pathway=p, status='completed')
            avg_s = round(subs.aggregate(a=Avg('readiness_score'))['a'] or 0)
            rows.append([p.title, p.user_count, subs.count(), f'{avg_s}%'])

    elif (dept_slug, section_slug) == ('leadership', 'funnel-leakage'):
        verified = User.objects.filter(is_phone_verified=True).count()
        registered = User.objects.filter(is_profile_completed=True).count()
        checkout_started = MembershipPayment.objects.values('user_id').distinct().count()
        paid = User.objects.filter(is_member=True).count()
        pathway_sel = User.objects.filter(selected_pathway__isnull=False).count()
        assessed = UserAssessmentSubmission.objects.filter(status='completed').values('user_id').distinct().count()
        stages = [
            ('OTP Verified', verified),
            ('Profile Registered', registered),
            ('Checkout Started', checkout_started),
            ('Paid Member', paid),
            ('Pathway Selected', pathway_sel),
            ('Initial Assessment Completed', assessed),
        ]
        kpis = [
            {'label': 'Verified → Paid Conversion', 'value': f"{round((paid / verified) * 100) if verified else 0}%", 'cls': 'kpi-emerald', 'icon': 'trending-up'},
            {'label': 'Registered → Paid Drop-Off', 'value': max(0, registered - paid), 'cls': 'kpi-rose', 'icon': 'filter'},
            {'label': 'Paid → Assessed Conversion', 'value': f"{round((assessed / paid) * 100) if paid else 0}%", 'cls': 'kpi-violet', 'icon': 'clipboard-check'},
            {'label': 'Exam / Admissions Funnel', 'value': 'Pending Phase 3', 'cls': 'kpi-amber', 'icon': 'clock'},
        ]
        columns = ['Funnel Stage', 'Users', 'Stage Conversion', 'Drop-Off (Leakage)']
        rows = []
        prev_val = None
        for label, count in stages:
            if prev_val is None:
                conv_str, leak_str = '100%', '—'
            else:
                conv_pct = round((count / prev_val) * 100) if prev_val else 0
                drop = max(0, prev_val - count)
                drop_pct = round((drop / prev_val) * 100) if prev_val else 0
                conv_str = f'{conv_pct}%'
                leak_str = f'{drop} ({drop_pct}%)'
            rows.append([label, count, conv_str, leak_str])
            prev_val = count

    elif (dept_slug, section_slug) == ('leadership', 'risks'):
        open_tickets = SupportTicket.objects.filter(status='open')
        failed_payments = MembershipPayment.objects.filter(status__in=('failed', 'cancelled'))
        hidden_posts = CommunityPost.objects.filter(is_active=False)
        unassigned_staff = User.objects.filter(is_staff=True, is_superuser=False, admin_role__isnull=True, department='')
        kpis = [
            {'label': 'Open Support Tickets', 'value': open_tickets.count(), 'cls': 'kpi-rose', 'icon': 'life-buoy'},
            {'label': 'Failed / Cancelled Payments', 'value': failed_payments.count(), 'cls': 'kpi-amber', 'icon': 'alert-triangle'},
            {'label': 'Moderated / Hidden Posts', 'value': hidden_posts.count(), 'cls': 'kpi-violet', 'icon': 'eye-off'},
            {'label': 'Unassigned Staff', 'value': unassigned_staff.count(), 'cls': 'kpi-cyan', 'icon': 'shield-alert'},
        ]
        columns = ['Risk Category', 'Count', 'Details']
        rows = [
            ['Open Support Tickets', open_tickets.count(), 'Tickets awaiting resolution'],
            ['Failed / Cancelled Payments', failed_payments.count(), 'Incomplete payment attempts'],
            ['Hidden Community Posts', hidden_posts.count(), 'Moderated content'],
            ['Unassigned Staff Accounts', unassigned_staff.count(), 'Staff in read-only fallback'],
        ]

    ctx.update(
        {
            'section_title': section_title,
            'section_subtitle': section_subtitle,
            'kpis': kpis,
            'columns': columns,
            'rows': rows,
            'export_links': export_links,
            'create_link': create_link,
            'filter_config': filter_config,
            'table_note': table_note,
        }
    )
    return render(request, 'dashboard/department_section.html', ctx)


@admin_perm_required('users.view', module='users')
def dashboard_users(request):
    users, q, status_filter = _filtered_users_queryset(request)

    ctx = _base_context(request, 'users')
    ctx.update(
        {
            'users': users[:100],
            'q': q,
            'status_filter': status_filter,
            'total_count': users.count(),
        }
    )
    return render(request, 'dashboard/users.html', ctx)


@never_cache
def dashboard_member_timeline(request, user_id):
    """
    Permission-scoped chronological Member Timeline.
    Strictly gates confidential payment and support records to their owning departments.
    - Finance staff with explicit `payments.view` access a dedicated payment-only timeline
      without granting general `users` module access or `users.view`.
    - Learning events require explicit `journey.view`; assessment events require explicit `assessments.view`.
    """
    viewer = request.user
    if not _is_valid_admin_session(viewer):
        return redirect(f"/dashboard/login/?next={request.get_full_path()}")

    eff_dept = viewer.effective_department
    is_finance_only_timeline = False

    if not viewer.is_superuser:
        req_dept = request.GET.get('dept', '').strip()
        if req_dept and req_dept != eff_dept:
            return _render_forbidden(
                request,
                'You cannot switch to or view another department dashboard.',
            )

        if eff_dept == 'finance':
            if not viewer.has_admin_perm('payments.view'):
                return _render_forbidden(
                    request,
                    'Finance timeline access requires explicit payments.view permission.',
                )
            is_finance_only_timeline = True
        else:
            if eff_dept and eff_dept not in MODULE_ALLOWED_DEPARTMENTS['users']:
                return _render_forbidden(
                    request,
                    'This module belongs to a different department.',
                )
            if not viewer.has_admin_perm('users.view'):
                return _render_forbidden(request)

    target = get_object_or_404(User.objects.select_related('selected_pathway'), pk=user_id)

    if (
        not viewer.is_superuser
        and getattr(viewer, 'assigned_pathway_id', None)
        and target.selected_pathway_id != viewer.assigned_pathway_id
    ):
        return _render_forbidden(request, 'You can only view timelines for members in your assigned pathway.')

    can_view_acquisition = not is_finance_only_timeline
    can_view_payments = bool(
        viewer.is_superuser or is_finance_only_timeline
    )
    can_view_support = bool(
        not is_finance_only_timeline
        and (viewer.is_superuser or (eff_dept == 'community' and viewer.has_admin_perm('support.view')))
    )
    can_view_assessments = bool(
        not is_finance_only_timeline
        and (viewer.is_superuser or viewer.has_admin_perm('assessments.view'))
    )
    can_view_learning = bool(
        not is_finance_only_timeline
        and (viewer.is_superuser or viewer.has_admin_perm('journey.view'))
    )
    can_view_community = bool(
        not is_finance_only_timeline
        and (viewer.is_superuser or (eff_dept == 'community' and viewer.has_admin_perm('community.view')))
    )

    events = []
    if can_view_acquisition:
        events.append(
            {
                'timestamp': target.created_at,
                'category': 'Acquisition',
                'badge': 'pill-violet',
                'title': 'Account Created',
                'detail': f"Phone verified: {'Yes' if target.is_phone_verified else 'No'} · Profile completed: {'Yes' if target.is_profile_completed else 'No'}",
            }
        )
        if target.membership_activated_at:
            events.append(
                {
                    'timestamp': target.membership_activated_at,
                    'category': 'Membership',
                    'badge': 'pill-green',
                    'title': f"Career Pass Activated ({target.career_pass_id or 'Active'})",
                    'detail': f"Pathway: {target.selected_pathway.title if target.selected_pathway else 'Not selected'}",
                }
            )

    payment_count = 0
    if can_view_payments:
        payment_rows = list(
            MembershipPayment.objects.filter(user=target).select_related('plan').order_by('-created_at')[:30]
        )
        payment_count = MembershipPayment.objects.filter(user=target).count()
        for p in payment_rows:
            events.append(
                {
                    'timestamp': p.paid_at or p.created_at,
                    'category': 'Payment',
                    'badge': 'pill-green' if p.status == 'paid' else 'pill-amber',
                    'title': f"Payment {p.status.title()} — ₹{p.amount}",
                    'detail': f"Ref: {p.razorpay_payment_id or p.razorpay_order_id} · Method: {(p.payment_method or 'unspecified').upper()}",
                }
            )

    if can_view_assessments:
        for s in UserAssessmentSubmission.objects.filter(user=target).select_related('pathway').order_by('-created_at')[:20]:
            events.append(
                {
                    'timestamp': s.completed_at or s.created_at,
                    'category': 'Assessment',
                    'badge': 'pill-cyan',
                    'title': f"Initial Assessment ({s.status.replace('_', ' ').title()}) — {s.readiness_score}%",
                    'detail': f"Pathway: {s.pathway.title if s.pathway else 'General'}",
                }
            )

    if can_view_learning:
        for sp in UserSessionProgress.objects.filter(user=target, status='completed').select_related('session').order_by('-completed_at', '-updated_at')[:20]:
            events.append(
                {
                    'timestamp': sp.completed_at or sp.updated_at,
                    'category': 'Learning',
                    'badge': 'pill-violet',
                    'title': f"Completed Session: {sp.session.title}",
                    'detail': f"Progress: {sp.progress_percent}%",
                }
            )
        for tp in UserTaskProgress.objects.filter(user=target, is_completed=True).select_related('task').order_by('-completed_at', '-updated_at')[:20]:
            events.append(
                {
                    'timestamp': tp.completed_at or tp.updated_at,
                    'category': 'Learning',
                    'badge': 'pill-green',
                    'title': f"Completed Task: {tp.task.title}",
                    'detail': 'Task marked complete',
                }
            )

    if can_view_community:
        for post in CommunityPost.objects.filter(author=target).order_by('-created_at')[:15]:
            events.append(
                {
                    'timestamp': post.created_at,
                    'category': 'Community',
                    'badge': 'pill-violet',
                    'title': f"Community Post #{post.id} ({'Visible' if post.is_active else 'Hidden'})",
                    'detail': post.content[:120],
                }
            )

    if can_view_support:
        for ticket in SupportTicket.objects.filter(user=target).order_by('-created_at')[:15]:
            events.append(
                {
                    'timestamp': ticket.created_at,
                    'category': 'Support',
                    'badge': 'pill-rose' if ticket.status != 'resolved' else 'pill-green',
                    'title': f"Support Ticket #{ticket.id}: {ticket.subject}",
                    'detail': f"Status: {ticket.status.title()}",
                }
            )

    events.sort(key=lambda e: e['timestamp'], reverse=True)

    ctx = _base_context(request, 'payments' if is_finance_only_timeline else 'users')
    ctx.update(
        {
            'member': target,
            'timeline_events': events,
            'is_finance_only_timeline': is_finance_only_timeline,
            'payment_count': payment_count,
            'can_view_acquisition': can_view_acquisition,
            'can_view_payments': can_view_payments,
            'can_view_support': can_view_support,
            'can_view_assessments': can_view_assessments,
            'can_view_learning': can_view_learning,
            'can_view_community': can_view_community,
        }
    )
    return render(request, 'dashboard/member_timeline.html', ctx)


@admin_perm_required(('users.approve', 'users.manage'), module='users')
@require_POST
def dashboard_activate_member(request, user_id):
    target = get_object_or_404(User, pk=user_id)
    if (
        not request.user.is_superuser
        and getattr(request.user, 'assigned_pathway_id', None)
        and target.selected_pathway_id != request.user.assigned_pathway_id
    ):
        return _render_forbidden(request, 'You can only manage members assigned to your pathway.')

    if not target.is_member:
        target.activate_membership()
        record_audit_log(
            request,
            action='member.activate',
            module='users',
            summary=f"Activated membership ({target.career_pass_id}) for {target.full_name or target.phone_number}",
            target_type='User',
            target_id=str(target.id),
            target_repr=str(target),
            changes={
                'is_member': {'from': False, 'to': True},
                'career_pass_id': target.career_pass_id,
            },
        )
        messages.success(
            request,
            f"Activated Career Pass ({target.career_pass_id}) for {target.full_name or target.phone_number}.",
        )
    return redirect(_safe_next_url(request, 'dashboard-users'))


@admin_perm_required('users.export', module='users')
def dashboard_export_users_csv(request):
    users_qs, q, status_filter = _filtered_users_queryset(request)
    rows = list(users_qs)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
    response['Content-Disposition'] = f'attachment; filename="synentry_users_{timestamp}.csv"'
    response['Cache-Control'] = 'no-store'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(
        [
            'User ID',
            'Full Name',
            'Phone',
            'Email',
            'Place',
            'Educational Qualification',
            'Is Member',
            'Career Pass ID',
            'Membership Activated At',
            'Pathway',
            'Level',
            'XP Points',
            'Assessment Completed',
            'Created At',
        ]
    )
    for u in rows:
        writer.writerow(
            [
                _safe_csv_cell(u.id),
                _safe_csv_cell(u.full_name),
                _safe_csv_cell(u.formatted_phone),
                _safe_csv_cell(u.email or ''),
                _safe_csv_cell(u.place),
                _safe_csv_cell(u.educational_qualification),
                _safe_csv_cell('Yes' if u.is_member else 'No'),
                _safe_csv_cell(u.career_pass_id or ''),
                _safe_csv_cell(u.membership_activated_at.isoformat() if u.membership_activated_at else ''),
                _safe_csv_cell(u.selected_pathway.title if u.selected_pathway else ''),
                _safe_csv_cell(u.level_badge),
                _safe_csv_cell(u.xp_points),
                _safe_csv_cell('Yes' if u.is_assessment_completed else 'No'),
                _safe_csv_cell(u.created_at.isoformat() if u.created_at else ''),
            ]
        )

    record_audit_log(
        request,
        action='export.users_csv',
        module='exports',
        summary=f"Exported {len(rows)} user records to CSV",
        target_type='User',
        changes={'status_filter': status_filter, 'query': q, 'row_count': len(rows)},
    )
    return response


@admin_perm_required('payments.view', module='payments')
def dashboard_payments(request):
    payments, status_filter = _filtered_payments_queryset(request)

    total_revenue = MembershipPayment.objects.filter(status='paid').aggregate(t=Sum('amount'))['t'] or 0
    paid_count = MembershipPayment.objects.filter(status='paid').count()
    cancelled_count = MembershipPayment.objects.filter(status='cancelled').count()

    ctx = _base_context(request, 'payments')
    ctx.update(
        {
            'payments': payments[:100],
            'status_filter': status_filter,
            'total_revenue': int(total_revenue),
            'paid_count': paid_count,
            'cancelled_count': cancelled_count,
        }
    )
    return render(request, 'dashboard/payments.html', ctx)


@admin_perm_required('payments.export', module='payments')
def dashboard_export_payments_csv(request):
    payments_qs, status_filter = _filtered_payments_queryset(request)
    rows = list(payments_qs)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
    response['Content-Disposition'] = f'attachment; filename="synentry_payments_{timestamp}.csv"'
    response['Cache-Control'] = 'no-store'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(
        [
            'Payment ID',
            'Member Name',
            'Phone',
            'Plan',
            'Amount (INR)',
            'Currency',
            'Razorpay Order ID',
            'Razorpay Payment ID',
            'Payment Method',
            'Method Detail',
            'Status',
            'Failure Reason',
            'Paid At',
            'Created At',
        ]
    )
    for p in rows:
        writer.writerow(
            [
                _safe_csv_cell(p.id),
                _safe_csv_cell(p.user.full_name or 'User'),
                _safe_csv_cell(p.user.formatted_phone),
                _safe_csv_cell(p.plan.name if p.plan else ''),
                _safe_csv_cell(p.amount),
                _safe_csv_cell(p.currency),
                _safe_csv_cell(p.razorpay_order_id),
                _safe_csv_cell(p.razorpay_payment_id or ''),
                _safe_csv_cell(p.payment_method),
                _safe_csv_cell(p.payment_method_detail),
                _safe_csv_cell(p.status),
                _safe_csv_cell(p.failure_reason),
                _safe_csv_cell(p.paid_at.isoformat() if p.paid_at else ''),
                _safe_csv_cell(p.created_at.isoformat() if p.created_at else ''),
            ]
        )

    record_audit_log(
        request,
        action='export.payments_csv',
        module='exports',
        summary=f"Exported {len(rows)} payment records to CSV",
        target_type='MembershipPayment',
        changes={'status_filter': status_filter, 'row_count': len(rows)},
    )
    return response


@admin_perm_required('assessments.view', module='assessments')
def dashboard_assessments(request):
    pathways = Pathway.objects.annotate(user_count=Count('users')).order_by('order')
    questions = AssessmentQuestion.objects.prefetch_related('options').order_by('step_number')
    submissions_qs = _scope_assessments_queryset(
        request.user,
        UserAssessmentSubmission.objects.select_related('user', 'pathway').order_by('-completed_at', '-created_at'),
    )
    if not request.user.is_superuser and getattr(request.user, 'assigned_pathway_id', None):
        pathways = pathways.filter(pk=request.user.assigned_pathway_id)
        questions = questions.filter(Q(pathway_id=request.user.assigned_pathway_id) | Q(pathway__isnull=True))

    ctx = _base_context(request, 'assessments')
    ctx.update(
        {
            'pathways': pathways,
            'questions': questions,
            'submissions': submissions_qs[:50],
        }
    )
    return render(request, 'dashboard/assessments.html', ctx)


@admin_perm_required('assessments.export', module='assessments')
def dashboard_export_assessments_csv(request):
    rows = list(
        _scope_assessments_queryset(
            request.user,
            UserAssessmentSubmission.objects.select_related('user', 'pathway').order_by(
                '-completed_at', '-created_at'
            ),
        )
    )

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
    response['Content-Disposition'] = f'attachment; filename="synentry_assessments_{timestamp}.csv"'
    response['Cache-Control'] = 'no-store'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(
        [
            'Submission ID',
            'Member Name',
            'Phone',
            'Pathway',
            'Status',
            'Readiness Score (%)',
            'Key Strengths',
            'Skill Gaps',
            'Recommended Next Steps',
            'Completed At',
            'Created At',
        ]
    )
    for s in rows:
        writer.writerow(
            [
                _safe_csv_cell(s.id),
                _safe_csv_cell(s.user.full_name or s.user.phone_number),
                _safe_csv_cell(s.user.formatted_phone),
                _safe_csv_cell(s.pathway.title if s.pathway else 'General'),
                _safe_csv_cell(s.status),
                _safe_csv_cell(s.readiness_score),
                _safe_csv_cell(', '.join(s.key_strengths or [])),
                _safe_csv_cell(', '.join(s.skill_gaps or [])),
                _safe_csv_cell(', '.join(s.recommended_next_steps or [])),
                _safe_csv_cell(s.completed_at.isoformat() if s.completed_at else ''),
                _safe_csv_cell(s.created_at.isoformat() if s.created_at else ''),
            ]
        )

    record_audit_log(
        request,
        action='export.assessments_csv',
        module='exports',
        summary=f"Exported {len(rows)} assessment records to CSV",
        target_type='UserAssessmentSubmission',
        changes={'row_count': len(rows)},
    )
    return response


@admin_perm_required('journey.view', module='journey')
def dashboard_journey(request):
    months = JourneyMonth.objects.prefetch_related('sessions', 'tasks').order_by('month_number')
    if not request.user.is_superuser and getattr(request.user, 'assigned_pathway_id', None):
        months = months.filter(Q(pathway_id=request.user.assigned_pathway_id) | Q(pathway__isnull=True))
    tools = CareerTool.objects.order_by('order')
    sessions_count = StudySession.objects.count()
    tasks_count = JourneyTask.objects.count()

    ctx = _base_context(request, 'journey')
    ctx.update(
        {
            'months': months,
            'tools': tools,
            'sessions_count': sessions_count,
            'tasks_count': tasks_count,
        }
    )
    return render(request, 'dashboard/journey.html', ctx)


@admin_perm_required('community.view', module='community')
def dashboard_community(request):
    posts = (
        CommunityPost.objects.select_related('author', 'attached_cv')
        .order_by('-created_at')[:50]
    )
    stories_count = CommunityStory.objects.count()
    cvs_count = UserCVDocument.objects.count()

    ctx = _base_context(request, 'community')
    ctx.update(
        {
            'posts': posts,
            'stories_count': stories_count,
            'cvs_count': cvs_count,
        }
    )
    return render(request, 'dashboard/community.html', ctx)


@admin_perm_required(('community.publish', 'community.moderate', 'community.edit'), module='community')
@require_POST
def dashboard_toggle_post(request, post_id):
    post = get_object_or_404(CommunityPost, pk=post_id)
    prev_state = post.is_active
    post.is_active = not post.is_active
    post.save(update_fields=['is_active', 'updated_at'])
    state = 'restored' if post.is_active else 'hidden'
    record_audit_log(
        request,
        action='post.restore' if post.is_active else 'post.hide',
        module='community',
        summary=f"Community post #{post.id} {state}",
        target_type='CommunityPost',
        target_id=str(post.id),
        target_repr=str(post),
        changes={'is_active': {'from': prev_state, 'to': post.is_active}},
    )
    messages.success(request, f"Post #{post.id} has been {state}.")
    return redirect(_safe_next_url(request, 'dashboard-community'))


@admin_perm_required('community.delete', module='community')
@require_POST
def dashboard_delete_post(request, post_id):
    post = get_object_or_404(CommunityPost, pk=post_id)
    deleted_id = str(post.id)
    post.delete()
    record_audit_log(
        request,
        action='post.delete',
        module='community',
        summary=f"Deleted community post #{deleted_id}",
        target_type='CommunityPost',
        target_id=deleted_id,
        changes={'deleted': True},
    )
    messages.success(request, f"Post #{deleted_id} has been deleted.")
    return redirect(_safe_next_url(request, 'dashboard-community'))


@admin_perm_required('support.view', module='support')
def dashboard_support(request):
    tickets = SupportTicket.objects.select_related('user').order_by('-created_at')[:50]
    faqs = HelpFAQ.objects.order_by('order')

    ctx = _base_context(request, 'support')
    ctx.update({'tickets': tickets, 'faqs': faqs})
    return render(request, 'dashboard/support.html', ctx)


@admin_perm_required(('support.approve', 'support.manage', 'support.edit'), module='support')
@require_POST
def dashboard_resolve_ticket(request, ticket_id):
    ticket = get_object_or_404(SupportTicket, pk=ticket_id)
    prev_status = ticket.status
    if ticket.status != 'resolved':
        ticket.status = 'resolved'
        ticket.save(update_fields=['status'])
        record_audit_log(
            request,
            action='ticket.resolve',
            module='support',
            summary=f"Resolved support ticket #{ticket.id} ({ticket.subject})",
            target_type='SupportTicket',
            target_id=str(ticket.id),
            target_repr=f"Ticket #{ticket.id}: {ticket.subject}",
            changes={'status': {'from': prev_status, 'to': 'resolved'}},
        )
        messages.success(request, f"Ticket #{ticket.id} marked as resolved.")
    return redirect(_safe_next_url(request, 'dashboard-support'))


@admin_perm_required('audit.view', module='audit')
def dashboard_audit_logs(request):
    q = request.GET.get('q', '').strip()
    module_filter = request.GET.get('module', 'all').strip()
    action_filter = request.GET.get('action', 'all').strip()

    logs = AuditLog.objects.select_related('actor').order_by('-created_at', '-id')
    if q:
        logs = logs.filter(
            Q(actor_identifier__icontains=q)
            | Q(actor_role__icontains=q)
            | Q(summary__icontains=q)
            | Q(target_repr__icontains=q)
            | Q(action__icontains=q)
        )
    if module_filter and module_filter != 'all':
        logs = logs.filter(module=module_filter)
    if action_filter and action_filter != 'all':
        logs = logs.filter(action=action_filter)

    modules = list(AuditLog.objects.values_list('module', flat=True).distinct().order_by('module'))
    actions = list(AuditLog.objects.values_list('action', flat=True).distinct().order_by('action'))

    ctx = _base_context(request, 'audit')
    ctx.update(
        {
            'logs': logs[:200],
            'q': q,
            'module_filter': module_filter,
            'action_filter': action_filter,
            'modules': modules,
            'actions': actions,
            'total_count': logs.count(),
        }
    )
    return render(request, 'dashboard/audit_logs.html', ctx)


@super_admin_required
def dashboard_roles(request):
    roles = AdminRole.objects.annotate(staff_count=Count('staff_users')).order_by('department', 'name')
    edit_role = None
    edit_id = request.GET.get('edit')
    if edit_id:
        edit_role = AdminRole.objects.filter(pk=edit_id).first()

    edit_staff = None
    edit_staff_id = request.GET.get('edit_staff')
    if edit_staff_id:
        edit_staff = User.objects.filter(pk=edit_staff_id, is_superuser=False).first()

    staff_users = (
        User.objects.filter(Q(is_staff=True) | Q(is_superuser=True))
        .select_related('admin_role', 'assigned_pathway')
        .order_by('-is_superuser', 'department', 'username', 'id')
    )
    pathways = Pathway.objects.order_by('order')

    ctx = _base_context(request, 'roles')
    ctx.update(
        {
            'roles': roles,
            'edit_role': edit_role,
            'edit_staff': edit_staff,
            'edit_staff_grants': (
                (edit_staff.custom_permissions or {}).get('grant', [])
                if edit_staff and isinstance(edit_staff.custom_permissions, dict)
                else []
            ),
            'edit_staff_revokes': (
                (edit_staff.custom_permissions or {}).get('revoke', [])
                if edit_staff and isinstance(edit_staff.custom_permissions, dict)
                else []
            ),
            'permission_choices': ADMIN_PERMISSION_CHOICES,
            'department_choices': DEPARTMENT_CHOICES,
            'role_type_choices': ROLE_TYPE_CHOICES,
            'staff_users': staff_users,
            'pathways': pathways,
        }
    )
    return render(request, 'dashboard/roles.html', ctx)


@super_admin_required
@require_POST
def dashboard_save_role(request):
    role_id = request.POST.get('role_id', '').strip()
    name = request.POST.get('name', '').strip()
    description = request.POST.get('description', '').strip()
    department = request.POST.get('department', '').strip()
    role_type = request.POST.get('role_type', 'department_staff').strip()
    is_active = request.POST.get('is_active') == 'on'
    raw_perms = request.POST.getlist('permissions')
    permissions = [p for p in raw_perms if p in VALID_ADMIN_PERMISSIONS]

    if department not in VALID_DEPARTMENTS:
        department = ''
    if role_type not in {'department_admin', 'department_staff'}:
        role_type = 'department_staff'

    if not name:
        messages.error(request, 'Role name is required.')
        return redirect('dashboard-roles')

    slug_val = slugify(name)
    if not slug_val:
        messages.error(request, 'Enter a valid alphanumeric role name.')
        return redirect('dashboard-roles')

    if role_id:
        role = get_object_or_404(AdminRole, pk=role_id)
        if AdminRole.objects.filter(Q(name__iexact=name) | Q(slug=slug_val)).exclude(pk=role.pk).exists():
            messages.error(request, f"Another role named '{name}' already exists.")
            return redirect('dashboard-roles')
        prev = {
            'name': role.name,
            'department': role.department,
            'role_type': role.role_type,
            'permissions': role.permissions,
            'is_active': role.is_active,
        }
        role.name = name
        role.slug = slug_val
        role.department = department
        role.role_type = role_type
        role.description = description
        role.permissions = permissions
        role.is_active = is_active
        role.save()
        record_audit_log(
            request,
            action='role.update',
            module='roles',
            summary=f"Updated Admin Role '{role.name}'",
            target_type='AdminRole',
            target_id=str(role.id),
            target_repr=role.name,
            changes={
                'from': prev,
                'to': {
                    'name': role.name,
                    'department': role.department,
                    'role_type': role.role_type,
                    'permissions': permissions,
                    'is_active': is_active,
                },
            },
        )
        messages.success(request, f"Updated role '{role.name}'.")
    else:
        if AdminRole.objects.filter(Q(name__iexact=name) | Q(slug=slug_val)).exists():
            messages.error(request, f"Role '{name}' already exists.")
            return redirect('dashboard-roles')
        role = AdminRole.objects.create(
            name=name,
            slug=slug_val,
            department=department,
            role_type=role_type,
            description=description,
            permissions=permissions,
            is_active=is_active,
        )
        record_audit_log(
            request,
            action='role.create',
            module='roles',
            summary=f"Created Admin Role '{role.name}'",
            target_type='AdminRole',
            target_id=str(role.id),
            target_repr=role.name,
            changes={
                'department': department,
                'role_type': role_type,
                'permissions': permissions,
                'is_active': is_active,
            },
        )
        messages.success(request, f"Created role '{role.name}'.")

    return redirect('dashboard-roles')


def _parse_custom_permissions(request, existing=None) -> dict:
    grants = sorted({p for p in request.POST.getlist('grant_permissions') if p in VALID_ADMIN_PERMISSIONS})
    revokes = sorted({p for p in request.POST.getlist('revoke_permissions') if p in VALID_ADMIN_PERMISSIONS})
    data = dict(existing) if isinstance(existing, dict) else {}
    data.pop('grant', None)
    data.pop('revoke', None)
    if grants:
        data['grant'] = grants
    if revokes:
        data['revoke'] = revokes
    return data


@super_admin_required
@require_POST
def dashboard_assign_staff_role(request):
    mode = request.POST.get('mode', 'assign').strip()
    role_id = request.POST.get('role_id', '').strip()
    role = AdminRole.objects.filter(pk=role_id).first() if role_id else None

    dept_val = request.POST.get('department', '').strip()
    if dept_val not in VALID_DEPARTMENTS:
        dept_val = ''
    if not dept_val and role and role.department:
        dept_val = role.department

    pathway_id = request.POST.get('assigned_pathway_id', '').strip()
    assigned_pathway = Pathway.objects.filter(pk=pathway_id).first() if pathway_id else None

    if mode == 'create_staff':
        username = request.POST.get('username', '').strip()
        phone_number = ''.join(ch for ch in request.POST.get('phone_number', '') if ch.isdigit())
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        custom_perms = _parse_custom_permissions(request)

        if not username or not phone_number or not password:
            messages.error(request, 'Username, phone number, and password are required to create a staff account.')
            return redirect('dashboard-roles')

        if User.objects.filter(Q(username__iexact=username) | Q(phone_number=phone_number)).exists():
            messages.error(request, 'A user with that username or phone number already exists.')
            return redirect('dashboard-roles')

        staff_user = User.objects.create_user(
            phone_number=phone_number,
            username=username,
            full_name=full_name or username,
            email=email or None,
            password=password,
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            department=dept_val,
            admin_role=role,
            assigned_pathway=assigned_pathway,
            custom_permissions=custom_perms,
        )
        record_audit_log(
            request,
            action='staff.create',
            module='roles',
            summary=f"Created staff account '{staff_user.username}' in '{dept_val or 'Unassigned'}' with role '{role.name if role else 'Unassigned'}'",
            target_type='User',
            target_id=str(staff_user.id),
            target_repr=str(staff_user),
            changes={
                'username': staff_user.username,
                'department': dept_val,
                'role': role.name if role else None,
                'custom_permissions': custom_perms,
                'is_staff': True,
            },
        )
        messages.success(request, f"Created staff account '{staff_user.username}'.")
        return redirect('dashboard-roles')

    target_id = request.POST.get('user_id', '').strip()
    target = get_object_or_404(User, pk=target_id)
    if target.is_superuser:
        messages.error(request, 'Super Admin accounts cannot be reassigned, modified, or deactivated here.')
        return redirect('dashboard-roles')

    if mode == 'edit_staff':
        username = request.POST.get('username', '').strip() or target.username
        phone_number = ''.join(ch for ch in request.POST.get('phone_number', '') if ch.isdigit()) or target.phone_number
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip()
        new_password = request.POST.get('password', '')
        is_active = request.POST.get('is_active') == 'on'
        custom_perms = _parse_custom_permissions(request, existing=target.custom_permissions)

        if User.objects.filter(username__iexact=username).exclude(pk=target.pk).exists():
            messages.error(request, f"Username '{username}' is already taken.")
            return redirect('dashboard-roles')
        if User.objects.filter(phone_number=phone_number).exclude(pk=target.pk).exists():
            messages.error(request, f"Phone '{phone_number}' is already in use.")
            return redirect('dashboard-roles')

        prev_snapshot = {
            'username': target.username,
            'department': target.department,
            'role': target.admin_role.name if target.admin_role else None,
            'is_active': target.is_active,
            'custom_permissions': target.custom_permissions,
        }
        target.username = username
        target.phone_number = phone_number
        target.full_name = full_name
        target.email = email or None
        target.department = dept_val
        target.admin_role = role
        target.assigned_pathway = assigned_pathway
        target.custom_permissions = custom_perms
        target.is_active = is_active
        target.is_staff = True
        if new_password:
            target.set_password(new_password)
        target.save()

        record_audit_log(
            request,
            action='staff.update',
            module='roles',
            summary=f"Updated staff account '{target.username or target.phone_number}'",
            target_type='User',
            target_id=str(target.id),
            target_repr=str(target),
            changes={
                'from': prev_snapshot,
                'to': {
                    'username': target.username,
                    'department': target.department,
                    'role': role.name if role else None,
                    'is_active': target.is_active,
                    'custom_permissions': custom_perms,
                    'password_changed': bool(new_password),
                },
            },
        )
        messages.success(request, f"Updated staff account '{target.username or target.phone_number}'.")
        return redirect('dashboard-roles')

    if mode == 'toggle_active':
        prev_active = target.is_active
        target.is_active = not target.is_active
        target.save(update_fields=['is_active', 'updated_at'])
        record_audit_log(
            request,
            action='staff.activate' if target.is_active else 'staff.deactivate',
            module='roles',
            summary=f"{'Activated' if target.is_active else 'Deactivated'} staff account '{target.username or target.phone_number}'",
            target_type='User',
            target_id=str(target.id),
            target_repr=str(target),
            changes={'is_active': {'from': prev_active, 'to': target.is_active}},
        )
        messages.success(
            request,
            f"{'Activated' if target.is_active else 'Deactivated'} {target.username or target.phone_number}.",
        )
        return redirect('dashboard-roles')

    prev_role = target.admin_role.name if target.admin_role else None
    prev_dept = target.department
    prev_staff = target.is_staff

    if request.POST.get('revoke_staff') == '1':
        target.is_staff = False
        target.admin_role = None
        target.department = ''
        target.custom_permissions = {}
        target.save(update_fields=['is_staff', 'admin_role', 'department', 'custom_permissions', 'updated_at'])
        record_audit_log(
            request,
            action='staff.revoke',
            module='roles',
            summary=f"Revoked staff access for {target.username or target.phone_number}",
            target_type='User',
            target_id=str(target.id),
            target_repr=str(target),
            changes={
                'previous_role': prev_role,
                'previous_department': prev_dept,
                'is_staff': {'from': prev_staff, 'to': False},
            },
        )
        messages.success(request, f"Revoked staff access for {target.username or target.phone_number}.")
    else:
        target.is_staff = True
        target.admin_role = role
        target.department = dept_val
        target.save(update_fields=['is_staff', 'admin_role', 'department', 'updated_at'])
        new_role = role.name if role else None
        record_audit_log(
            request,
            action='role.assign',
            module='roles',
            summary=f"Assigned role '{new_role or 'Unassigned'}' ({dept_val or 'Unassigned'}) to {target.username or target.phone_number}",
            target_type='User',
            target_id=str(target.id),
            target_repr=str(target),
            changes={
                'previous_role': prev_role,
                'new_role': new_role,
                'previous_department': prev_dept,
                'new_department': dept_val,
            },
        )
        messages.success(
            request,
            f"Updated role for {target.username or target.phone_number} to '{new_role or 'Unassigned'}'.",
        )

    return redirect('dashboard-roles')
