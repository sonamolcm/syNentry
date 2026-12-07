from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from app.dashboard_views import (
    dashboard_activate_member,
    dashboard_assessments,
    dashboard_assign_staff_role,
    dashboard_audit_logs,
    dashboard_community,
    dashboard_delete_post,
    dashboard_department_home,
    dashboard_department_section,
    dashboard_export_assessments_csv,
    dashboard_export_payments_csv,
    dashboard_export_users_csv,
    dashboard_force_password_change,
    dashboard_journey,
    dashboard_login,
    dashboard_logout,
    dashboard_member_timeline,
    dashboard_overview,
    dashboard_payments,
    dashboard_resolve_ticket,
    dashboard_roles,
    dashboard_save_role,
    dashboard_super_admin_home,
    dashboard_super_admin_section,
    dashboard_support,
    dashboard_toggle_post,
    dashboard_users,
)


def health_check(request):
    return JsonResponse(
        {
            'status': 'ok',
            'service': 'Synentry Career Pass API',
            'admin_dashboard': '/dashboard/',
            'django_admin': '/admin/',
            'docs_swagger': '/api/docs/',
            'docs_redoc': '/api/redoc/',
        }
    )


def custom_404(request, exception=None):
    return JsonResponse(
        {
            'detail': f"Endpoint '{request.path}' not found.",
            'docs': '/api/docs/',
        },
        status=404,
    )


handler404 = 'project.urls.custom_404'

urlpatterns = [
    path('', health_check, name='root-health'),
    path('admin/', admin.site.urls),
    # Custom Colourful Aesthetic Admin Panel
    path('dashboard/', dashboard_overview, name='dashboard-overview'),
    path('dashboard/super-admin/', dashboard_super_admin_home, name='dashboard-super-home'),
    path('dashboard/super-admin/section/<slug:section_slug>/', dashboard_super_admin_section, name='dashboard-super-section'),
    path('dashboard/dept/<slug:dept_slug>/', dashboard_department_home, name='dashboard-dept-home'),
    path('dashboard/dept/<slug:dept_slug>/<slug:section_slug>/', dashboard_department_section, name='dashboard-dept-section'),
    path('dashboard/login/', dashboard_login, name='dashboard-login'),
    path('dashboard/change-password/', dashboard_force_password_change, name='dashboard-change-password'),
    path('dashboard/logout/', dashboard_logout, name='dashboard-logout'),
    path('dashboard/users/', dashboard_users, name='dashboard-users'),
    path('dashboard/users/export/', dashboard_export_users_csv, name='dashboard-export-users'),
    path('dashboard/users/<int:user_id>/timeline/', dashboard_member_timeline, name='dashboard-member-timeline'),
    path('dashboard/users/<int:user_id>/activate/', dashboard_activate_member, name='dashboard-activate-member'),
    path('dashboard/payments/', dashboard_payments, name='dashboard-payments'),
    path('dashboard/payments/export/', dashboard_export_payments_csv, name='dashboard-export-payments'),
    path('dashboard/assessments/', dashboard_assessments, name='dashboard-assessments'),
    path('dashboard/assessments/export/', dashboard_export_assessments_csv, name='dashboard-export-assessments'),
    path('dashboard/journey/', dashboard_journey, name='dashboard-journey'),
    path('dashboard/community/', dashboard_community, name='dashboard-community'),
    path('dashboard/community/posts/<int:post_id>/toggle/', dashboard_toggle_post, name='dashboard-toggle-post'),
    path('dashboard/community/posts/<int:post_id>/delete/', dashboard_delete_post, name='dashboard-delete-post'),
    path('dashboard/support/', dashboard_support, name='dashboard-support'),
    path('dashboard/support/<int:ticket_id>/resolve/', dashboard_resolve_ticket, name='dashboard-resolve-ticket'),
    path('dashboard/audit-logs/', dashboard_audit_logs, name='dashboard-audit-logs'),
    path('dashboard/roles/', dashboard_roles, name='dashboard-roles'),
    path('dashboard/roles/save/', dashboard_save_role, name='dashboard-save-role'),
    path('dashboard/roles/assign/', dashboard_assign_staff_role, name='dashboard-assign-role'),
    # REST APIs
    path('api/', include('app.urls')),
    # OpenAPI / Swagger UI
    re_path(r'^api/schema/?$', SpectacularAPIView.as_view(), name='schema'),
    re_path(r'^api/docs/?$', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    re_path(r'^api/redoc/?$', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
