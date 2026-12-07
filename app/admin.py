from django import forms
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from .dashboard_views import record_audit_log
from .models import (
    AdminRole,
    AssessmentOption,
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
    Notification,
    OTPVerification,
    Pathway,
    PostBookmark,
    PostComment,
    PostLike,
    StudySession,
    SupportTicket,
    User,
    UserAssessmentSubmission,
    UserCVDocument,
    UserFollow,
    UserSessionProgress,
    UserTaskProgress,
)


class SynentryAdminAuthForm(AdminAuthenticationForm):
    username = forms.CharField(
        label='Username',
        widget=forms.TextInput(attrs={'autofocus': True, 'placeholder': 'Enter username'}),
    )


admin.site.site_header = 'Synentry Admin'
admin.site.site_title = 'Synentry Control Center'
admin.site.index_title = 'Synentry Management'
admin.site.login_form = SynentryAdminAuthForm


class AuditedModelAdminMixin:
    """Records Django Admin create, update, and delete actions in AuditLog."""

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        changed_fields = list(form.changed_data) if form is not None else []
        record_audit_log(
            request,
            action='admin.model_update' if change else 'admin.model_create',
            module='admin',
            summary=f"{'Updated' if change else 'Created'} {obj._meta.verbose_name} ({obj})",
            target_type=obj.__class__.__name__,
            target_id=str(obj.pk),
            target_repr=str(obj),
            changes={'changed_fields': changed_fields},
        )

    def delete_model(self, request, obj):
        obj_pk = str(obj.pk)
        obj_repr = str(obj)
        obj_type = obj.__class__.__name__
        super().delete_model(request, obj)
        record_audit_log(
            request,
            action='admin.model_delete',
            module='admin',
            summary=f"Deleted {obj._meta.verbose_name} ({obj_repr})",
            target_type=obj_type,
            target_id=obj_pk,
            target_repr=obj_repr,
        )

    def delete_queryset(self, request, queryset):
        total_count = queryset.count()
        raw_ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:101])
        truncated = len(raw_ids) > 100
        sample_ids = [str(pk) for pk in raw_ids[:100]]
        model_name = queryset.model.__name__
        verbose_plural = str(queryset.model._meta.verbose_name_plural)
        super().delete_queryset(request, queryset)
        record_audit_log(
            request,
            action='admin.model_bulk_delete',
            module=getattr(self, 'rbac_module', '') or 'admin',
            summary=f"Bulk deleted {total_count} {verbose_plural}",
            target_type=model_name,
            target_id=sample_ids[0] if total_count == 1 else '',
            target_repr='',
            changes={
                'model': model_name,
                'deleted_count': total_count,
                'sample_ids': sample_ids,
                'truncated': truncated,
            },
        )


class RBACModelAdminMixin:
    """
    Enforces department isolation, granular CRUD permissions, assigned_pathway
    record scoping, and strict separation between publish and edit permissions.
    """

    rbac_module = ''
    rbac_departments = ()
    publish_field = None
    pathway_scope_lookup = None

    def _is_super(self, request):
        user = getattr(request, 'user', None)
        return bool(user and user.is_active and user.is_superuser)

    def _check_dept(self, request):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.is_superuser:
            return True
        if not user.is_staff:
            return False
        eff_dept = getattr(user, 'effective_department', '')
        if eff_dept and self.rbac_departments:
            return eff_dept in self.rbac_departments
        return True

    def _check_obj_scope(self, request, obj):
        user = getattr(request, 'user', None)
        if obj is None or not user or user.is_superuser:
            return True
        assigned_pid = getattr(user, 'assigned_pathway_id', None)
        if not assigned_pid or not self.pathway_scope_lookup:
            return True
        if self.pathway_scope_lookup == 'pk':
            return getattr(obj, 'pk', None) == assigned_pid
        if self.pathway_scope_lookup == 'selected_pathway_id':
            return getattr(obj, 'selected_pathway_id', None) == assigned_pid
        if self.pathway_scope_lookup == 'pathway_nullable':
            return getattr(obj, 'pathway_id', None) in (None, assigned_pid)
        if self.pathway_scope_lookup == 'pathway_id':
            return getattr(obj, 'pathway_id', None) == assigned_pid
        if self.pathway_scope_lookup == 'journey_month_pathway_nullable':
            jm = getattr(obj, 'journey_month', None)
            return jm is None or getattr(jm, 'pathway_id', None) in (None, assigned_pid)
        return True

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        user = getattr(request, 'user', None)
        if not user or user.is_superuser:
            return qs
        assigned_pid = getattr(user, 'assigned_pathway_id', None)
        if not assigned_pid or not self.pathway_scope_lookup:
            return qs
        if self.pathway_scope_lookup == 'pk':
            return qs.filter(pk=assigned_pid)
        if self.pathway_scope_lookup == 'selected_pathway_id':
            return qs.filter(selected_pathway_id=assigned_pid)
        if self.pathway_scope_lookup == 'pathway_nullable':
            return qs.filter(pathway_id__in=[assigned_pid]) | qs.filter(pathway__isnull=True)
        if self.pathway_scope_lookup == 'pathway_id':
            return qs.filter(pathway_id=assigned_pid)
        if self.pathway_scope_lookup == 'journey_month_pathway_nullable':
            return (
                qs.filter(journey_month__pathway_id=assigned_pid)
                | qs.filter(journey_month__pathway__isnull=True)
            )
        return qs

    def has_view_permission(self, request, obj=None):
        if self._is_super(request):
            return True
        if not self._check_dept(request) or not self.rbac_module:
            return False
        if not request.user.has_admin_perm(f'{self.rbac_module}.view'):
            return False
        return self._check_obj_scope(request, obj)

    def has_add_permission(self, request):
        if self._is_super(request):
            return True
        if not self._check_dept(request) or not self.rbac_module:
            return False
        return request.user.has_admin_perm(f'{self.rbac_module}.create')

    def has_change_permission(self, request, obj=None):
        if self._is_super(request):
            return True
        if not self._check_dept(request) or not self.rbac_module:
            return False
        # Strictly require .edit permission; .publish alone MUST NOT grant change form access.
        if not request.user.has_admin_perm(f'{self.rbac_module}.edit'):
            return False
        return self._check_obj_scope(request, obj)

    def has_delete_permission(self, request, obj=None):
        if self._is_super(request):
            return True
        if not self._check_dept(request) or not self.rbac_module:
            return False
        if not request.user.has_admin_perm(f'{self.rbac_module}.delete'):
            return False
        return self._check_obj_scope(request, obj)

    def has_publish_visibility_permission(self, request):
        if not self.publish_field:
            return False
        if self._is_super(request):
            return True
        if not self._check_dept(request) or not self.rbac_module:
            return False
        return (
            request.user.has_admin_perm(f'{self.rbac_module}.publish')
            or request.user.has_admin_perm(f'{self.rbac_module}.edit')
        )

    def has_module_permission(self, request):
        return (
            self.has_view_permission(request)
            or self.has_add_permission(request)
            or self.has_change_permission(request)
            or self.has_delete_permission(request)
            or self.has_publish_visibility_permission(request)
        )

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not self.publish_field:
            actions.pop('publish_selected', None)
            actions.pop('unpublish_selected', None)
        return actions

    @admin.action(permissions=['publish_visibility'], description='Publish / Activate selected records')
    def publish_selected(self, request, queryset):
        if not self.publish_field:
            return
        total_count = queryset.count()
        raw_ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:101])
        truncated = len(raw_ids) > 100
        sample_ids = [str(pk) for pk in raw_ids[:100]]
        queryset.update(**{self.publish_field: True})
        record_audit_log(
            request,
            action=f'{self.rbac_module}.publish',
            module=self.rbac_module or 'admin',
            summary=f"Published/activated {total_count} {self.model._meta.verbose_name_plural} via Django Admin",
            target_type=self.model.__name__,
            target_id=sample_ids[0] if total_count == 1 else '',
            changes={
                self.publish_field: True,
                'count': total_count,
                'sample_ids': sample_ids,
                'truncated': truncated,
            },
        )

    @admin.action(permissions=['publish_visibility'], description='Unpublish / Hide selected records')
    def unpublish_selected(self, request, queryset):
        if not self.publish_field:
            return
        total_count = queryset.count()
        raw_ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:101])
        truncated = len(raw_ids) > 100
        sample_ids = [str(pk) for pk in raw_ids[:100]]
        queryset.update(**{self.publish_field: False})
        record_audit_log(
            request,
            action=f'{self.rbac_module}.unpublish',
            module=self.rbac_module or 'admin',
            summary=f"Unpublished/hidden {total_count} {self.model._meta.verbose_name_plural} via Django Admin",
            target_type=self.model.__name__,
            target_id=sample_ids[0] if total_count == 1 else '',
            changes={
                self.publish_field: False,
                'count': total_count,
                'sample_ids': sample_ids,
                'truncated': truncated,
            },
        )


@admin.register(AdminRole)
class AdminRoleAdmin(AuditedModelAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'slug', 'department', 'role_type', 'is_active', 'updated_at')
    list_filter = ('department', 'role_type', 'is_active')
    search_fields = ('name', 'slug', 'description')
    prepopulated_fields = {'slug': ('name',)}

    def _is_super(self, request):
        return bool(request.user and request.user.is_active and request.user.is_superuser)

    def has_module_permission(self, request):
        return self._is_super(request)

    def has_view_permission(self, request, obj=None):
        return self._is_super(request)

    def has_add_permission(self, request):
        return self._is_super(request)

    def has_change_permission(self, request, obj=None):
        return self._is_super(request)

    def has_delete_permission(self, request, obj=None):
        return self._is_super(request)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        'created_at',
        'actor_identifier',
        'actor_role',
        'module',
        'action',
        'target_type',
        'target_id',
        'summary',
        'ip_address',
    )
    list_filter = ('module', 'action')
    search_fields = ('actor_identifier', 'actor_role', 'summary', 'target_repr', 'target_id')
    readonly_fields = (
        'actor',
        'actor_identifier',
        'actor_role',
        'action',
        'module',
        'target_type',
        'target_id',
        'target_repr',
        'summary',
        'changes',
        'ip_address',
        'created_at',
    )
    actions = None

    def has_module_permission(self, request):
        user = getattr(request, 'user', None)
        if not user or not user.is_active:
            return False
        if user.is_superuser:
            return True
        if not user.is_staff:
            return False
        eff_dept = getattr(user, 'effective_department', '')
        if eff_dept and eff_dept != 'leadership':
            return False
        return user.has_admin_perm('audit.view')

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(User)
class UserAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, BaseUserAdmin):
    rbac_module = 'users'
    rbac_departments = ('growth', 'community', 'admissions', 'leadership')
    pathway_scope_lookup = 'selected_pathway_id'
    ordering = ['-created_at']
    list_display = (
        'id',
        'username',
        'phone_number',
        'full_name',
        'is_member',
        'career_pass_id',
        'department',
        'admin_role',
        'selected_pathway',
        'level',
        'is_assessment_completed',
        'created_at',
    )
    list_filter = (
        'is_member',
        'is_profile_completed',
        'is_assessment_completed',
        'selected_pathway',
        'is_staff',
        'department',
        'admin_role',
    )
    search_fields = ('username', 'phone_number', 'full_name', 'career_pass_id', 'place')
    fieldsets = (
        ('Credentials', {'fields': ('username', 'country_code', 'phone_number', 'password')}),
        (
            'Personal Info',
            {
                'fields': (
                    'full_name',
                    'email',
                    'date_of_birth',
                    'place',
                    'educational_qualification',
                    'bio',
                    'avatar',
                    'avatar_bg_color',
                )
            },
        ),
        (
            'Synentry Membership & Journey',
            {
                'fields': (
                    'is_phone_verified',
                    'is_profile_completed',
                    'is_member',
                    'career_pass_id',
                    'membership_activated_at',
                    'journey_started_at',
                    'selected_pathway',
                    'is_assessment_completed',
                    'level',
                    'level_title',
                    'xp_points',
                    'notifications_enabled',
                )
            },
        ),
        (
            'Permissions & Department Access',
            {
                'fields': (
                    'is_active',
                    'is_staff',
                    'is_superuser',
                    'department',
                    'admin_role',
                    'assigned_pathway',
                    'custom_permissions',
                    'groups',
                    'user_permissions',
                )
            },
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': ('country_code', 'phone_number', 'full_name', 'password1', 'password2'),
            },
        ),
    )

    def has_change_permission(self, request, obj=None):
        if obj is not None and (obj.is_superuser or obj.is_staff) and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj=obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and (obj.is_superuser or obj.is_staff) and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj=obj)

    def delete_queryset(self, request, queryset):
        if not request.user.is_superuser and queryset.filter(Q(is_superuser=True) | Q(is_staff=True)).exists():
            raise PermissionDenied('Only Super Admin can delete staff or Super Admin accounts.')
        return super().delete_queryset(request, queryset)

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj=obj))
        if not request.user.is_superuser:
            readonly.extend(
                [
                    'is_active',
                    'is_superuser',
                    'is_staff',
                    'department',
                    'admin_role',
                    'assigned_pathway',
                    'custom_permissions',
                    'groups',
                    'user_permissions',
                    'password',
                ]
            )
        return tuple(dict.fromkeys(readonly))


@admin.register(OTPVerification)
class OTPVerificationAdmin(admin.ModelAdmin):
    list_display = ('phone_number', 'otp_code', 'purpose', 'is_verified', 'attempts', 'expires_at', 'created_at')
    list_filter = ('purpose', 'is_verified')
    search_fields = ('phone_number', 'otp_code')

    def _is_super(self, request):
        return bool(request.user and request.user.is_active and request.user.is_superuser)

    def has_module_permission(self, request):
        return self._is_super(request)

    def has_view_permission(self, request, obj=None):
        return self._is_super(request)

    def has_add_permission(self, request):
        return self._is_super(request)

    def has_change_permission(self, request, obj=None):
        return self._is_super(request)

    def has_delete_permission(self, request, obj=None):
        return self._is_super(request)


@admin.register(MembershipPlan)
class MembershipPlanAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'payments'
    rbac_departments = ('finance',)
    publish_field = 'is_active'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('name', 'fee_inr', 'currency', 'is_active', 'updated_at')


@admin.register(MembershipPayment)
class MembershipPaymentAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'payments'
    rbac_departments = ('finance',)
    list_display = ('user', 'amount', 'razorpay_order_id', 'payment_method', 'status', 'paid_at', 'created_at')
    list_filter = ('status', 'payment_method')
    search_fields = ('razorpay_order_id', 'razorpay_payment_id', 'user__phone_number')


@admin.register(Pathway)
class PathwayAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'pathways'
    rbac_departments = ('academic', 'leadership')
    publish_field = 'is_active'
    pathway_scope_lookup = 'pk'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('order', 'title', 'slug', 'subtitle', 'is_active')
    prepopulated_fields = {'slug': ('title',)}


class AssessmentOptionInline(admin.TabularInline):
    model = AssessmentOption
    extra = 4

    def _parent_admin(self):
        return admin.site._registry[AssessmentQuestion]

    def _check_parent_scope(self, request, obj=None):
        parent = self._parent_admin()
        return parent._check_dept(request) and parent._check_obj_scope(request, obj)

    def has_view_permission(self, request, obj=None):
        parent = self._parent_admin()
        if parent._is_super(request):
            return True
        return self._check_parent_scope(request, obj) and request.user.has_admin_perm('assessments.view')

    def has_add_permission(self, request, obj=None):
        parent = self._parent_admin()
        if parent._is_super(request):
            return True
        return self._check_parent_scope(request, obj) and request.user.has_admin_perm('assessments.create')

    def has_change_permission(self, request, obj=None):
        parent = self._parent_admin()
        if parent._is_super(request):
            return True
        return self._check_parent_scope(request, obj) and request.user.has_admin_perm('assessments.edit')

    def has_delete_permission(self, request, obj=None):
        parent = self._parent_admin()
        if parent._is_super(request):
            return True
        return self._check_parent_scope(request, obj) and request.user.has_admin_perm('assessments.delete')


@admin.register(AssessmentQuestion)
class AssessmentQuestionAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'assessments'
    rbac_departments = ('academic', 'admissions', 'leadership')
    publish_field = 'is_active'
    pathway_scope_lookup = 'pathway_nullable'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('step_number', 'question_text', 'pathway', 'allow_multiple', 'is_active')
    list_filter = ('pathway', 'is_active')
    inlines = [AssessmentOptionInline]


@admin.register(UserAssessmentSubmission)
class UserAssessmentSubmissionAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'assessments'
    rbac_departments = ('academic', 'admissions', 'leadership')
    pathway_scope_lookup = 'pathway_id'
    list_display = ('user', 'pathway', 'status', 'readiness_score', 'completed_at', 'created_at')
    list_filter = ('status', 'pathway')


@admin.register(JourneyMonth)
class JourneyMonthAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')
    publish_field = 'is_active'
    pathway_scope_lookup = 'pathway_nullable'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('month_number', 'title', 'unlock_offset_days', 'pathway', 'is_active')


@admin.register(StudySession)
class StudySessionAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')
    publish_field = 'is_active'
    pathway_scope_lookup = 'journey_month_pathway_nullable'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('journey_month', 'session_number', 'title', 'duration_minutes', 'xp_reward', 'is_weekly_focus', 'is_active')
    list_filter = ('journey_month', 'is_weekly_focus', 'is_active')


@admin.register(JourneyTask)
class JourneyTaskAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')
    publish_field = 'is_active'
    pathway_scope_lookup = 'journey_month_pathway_nullable'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('journey_month', 'order', 'title', 'xp_reward', 'is_active')
    list_filter = ('journey_month', 'is_active')


@admin.register(CareerTool)
class CareerToolAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')
    publish_field = 'is_active'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('order', 'name', 'slug', 'is_ai_powered', 'is_active')


@admin.register(UserCVDocument)
class UserCVDocumentAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')
    list_display = ('title', 'user', 'is_ai_verified', 'ai_score', 'updated_at')


@admin.register(CommunityPost)
class CommunityPostAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')
    publish_field = 'is_active'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('id', 'author', 'likes_count', 'comments_count', 'shares_count', 'is_pinned', 'is_active', 'created_at')
    list_filter = ('is_pinned', 'is_active')


@admin.register(CommunityStory)
class CommunityStoryAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')
    list_display = ('id', 'user', 'caption', 'expires_at', 'created_at')


@admin.register(PostComment)
class PostCommentAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')
    list_display = ('id', 'post', 'author', 'created_at')


@admin.register(PostLike)
class PostLikeAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')


@admin.register(PostBookmark)
class PostBookmarkAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')


@admin.register(UserFollow)
class UserFollowAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')


@admin.register(UserSessionProgress)
class UserSessionProgressAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')


@admin.register(UserTaskProgress)
class UserTaskProgressAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'journey'
    rbac_departments = ('academic', 'community', 'leadership')


@admin.register(Notification)
class NotificationAdmin(RBACModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'community'
    rbac_departments = ('community', 'leadership')


@admin.register(HelpFAQ)
class HelpFAQAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'support'
    rbac_departments = ('community',)
    publish_field = 'is_active'
    actions = ['publish_selected', 'unpublish_selected']
    list_display = ('order', 'question', 'category', 'is_active')
    list_filter = ('category', 'is_active')


@admin.register(SupportTicket)
class SupportTicketAdmin(RBACModelAdminMixin, AuditedModelAdminMixin, admin.ModelAdmin):
    rbac_module = 'support'
    rbac_departments = ('community',)
    list_display = ('id', 'user', 'phone_number', 'subject', 'status', 'created_at')
    list_filter = ('status',)
