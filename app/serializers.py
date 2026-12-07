from datetime import datetime
from rest_framework import serializers

from .models import (
    AssessmentOption,
    AssessmentQuestion,
    CareerTool,
    CommunityPost,
    CommunityStory,
    HelpFAQ,
    JourneyMonth,
    JourneyTask,
    MembershipPayment,
    MembershipPlan,
    Notification,
    Pathway,
    PostComment,
    StudySession,
    SupportTicket,
    User,
    UserAssessmentSubmission,
    UserCVDocument,
    UserSessionProgress,
    UserTaskProgress,
)
from .services import clean_phone_number, humanize_time_ago


class FlexibleDateField(serializers.DateField):
    """Accepts both ISO (YYYY-MM-DD) and UI format (DD/MM/YYYY or DD-MM-YYYY) from Screen 3."""

    def to_internal_value(self, value):
        if isinstance(value, str):
            cleaned = value.strip().replace(' ', '')
            for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d'):
                try:
                    return datetime.strptime(cleaned, fmt).date()
                except ValueError:
                    continue
        return super().to_internal_value(value)


# ---------------------------------------------------------------------------
# Auth & Profile Serializers (Screens 1, 2, 3, 14)
# ---------------------------------------------------------------------------

class SendOTPSerializer(serializers.Serializer):
    country_code = serializers.CharField(max_length=8, default='+91', required=False)
    phone_number = serializers.CharField(max_length=20)

    def validate_phone_number(self, value):
        cleaned = clean_phone_number(value)
        if len(cleaned) < 8 or len(cleaned) > 15:
            raise serializers.ValidationError('Enter a valid phone number (8 to 15 digits).')
        return cleaned


class VerifyOTPSerializer(serializers.Serializer):
    country_code = serializers.CharField(max_length=8, default='+91', required=False)
    phone_number = serializers.CharField(max_length=20)
    otp = serializers.CharField(min_length=4, max_length=6)

    def validate_phone_number(self, value):
        cleaned = clean_phone_number(value)
        if len(cleaned) < 8 or len(cleaned) > 15:
            raise serializers.ValidationError('Enter a valid phone number.')
        return cleaned


class PathwaySerializer(serializers.ModelSerializer):
    is_selected = serializers.SerializerMethodField()

    class Meta:
        model = Pathway
        fields = [
            'id',
            'title',
            'slug',
            'subtitle',
            'icon',
            'accent_color',
            'order',
            'is_selected',
        ]

    def get_is_selected(self, obj):
        request = self.context.get('request')
        if request and request.user and request.user.is_authenticated:
            return request.user.selected_pathway_id == obj.id
        return False


class UserProfileSerializer(serializers.ModelSerializer):
    first_name = serializers.ReadOnlyField()
    initials = serializers.ReadOnlyField()
    level_badge = serializers.ReadOnlyField()
    formatted_phone = serializers.ReadOnlyField()
    onboarding_step = serializers.ReadOnlyField()
    avatar_url = serializers.SerializerMethodField()
    selected_pathway = PathwaySerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            'id',
            'country_code',
            'phone_number',
            'formatted_phone',
            'full_name',
            'first_name',
            'initials',
            'email',
            'date_of_birth',
            'place',
            'educational_qualification',
            'bio',
            'avatar',
            'avatar_url',
            'avatar_bg_color',
            'level',
            'level_title',
            'level_badge',
            'xp_points',
            'is_phone_verified',
            'is_profile_completed',
            'is_member',
            'career_pass_id',
            'membership_activated_at',
            'selected_pathway',
            'is_assessment_completed',
            'notifications_enabled',
            'onboarding_step',
            'created_at',
        ]
        read_only_fields = [
            'id',
            'country_code',
            'phone_number',
            'level',
            'level_title',
            'xp_points',
            'is_phone_verified',
            'is_profile_completed',
            'is_member',
            'career_pass_id',
            'membership_activated_at',
            'is_assessment_completed',
            'created_at',
        ]

    def get_avatar_url(self, obj):
        if obj.avatar:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.avatar.url)
            return obj.avatar.url
        return None


class RegisterAccountSerializer(serializers.ModelSerializer):
    """Screen 3: Create Account form (works with Authorization header OR phone_number in body)."""

    country_code = serializers.CharField(max_length=8, required=False, default='+91')
    phone_number = serializers.CharField(max_length=20, required=False, validators=[])
    full_name = serializers.CharField(max_length=150, required=True)
    date_of_birth = FlexibleDateField(required=True)
    place = serializers.CharField(max_length=120, required=True)
    educational_qualification = serializers.CharField(max_length=200, required=True)

    class Meta:
        model = User
        fields = [
            'country_code',
            'phone_number',
            'full_name',
            'date_of_birth',
            'place',
            'educational_qualification',
            'email',
        ]

    def validate_phone_number(self, value):
        if not value:
            return value
        cleaned = clean_phone_number(value)
        if len(cleaned) < 8 or len(cleaned) > 15:
            raise serializers.ValidationError('Enter a valid phone number (8 to 15 digits).')
        return cleaned


class EditProfileSerializer(serializers.ModelSerializer):
    """Screen 14: Edit Profile."""

    date_of_birth = FlexibleDateField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = [
            'full_name',
            'date_of_birth',
            'place',
            'educational_qualification',
            'email',
            'bio',
            'avatar_bg_color',
        ]


class NotificationSettingsSerializer(serializers.ModelSerializer):
    """Screen 14: Notifications toggle ('Session reminders & updates')."""

    class Meta:
        model = User
        fields = ['notifications_enabled']


# ---------------------------------------------------------------------------
# Membership & Razorpay Serializers (Screens 4, 5, 6, 7)
# ---------------------------------------------------------------------------

class MembershipPlanSerializer(serializers.ModelSerializer):
    total_payable = serializers.DecimalField(source='fee_inr', max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = MembershipPlan
        fields = [
            'id',
            'name',
            'slug',
            'subtitle',
            'fee_inr',
            'total_payable',
            'currency',
            'benefits',
        ]


class VerifyPaymentSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    razorpay_signature = serializers.CharField(max_length=255, required=False, allow_blank=True)
    payment_method = serializers.ChoiceField(
        choices=['upi', 'card', 'netbanking', ''],
        required=False,
        default='upi',
    )
    payment_method_detail = serializers.CharField(max_length=120, required=False, allow_blank=True)


class CancelPaymentSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    reason = serializers.CharField(
        max_length=255,
        required=False,
        default='Payment cancelled. Please try again.',
    )


class MembershipPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = MembershipPayment
        fields = [
            'id',
            'amount',
            'currency',
            'razorpay_order_id',
            'razorpay_payment_id',
            'payment_method',
            'payment_method_detail',
            'status',
            'failure_reason',
            'paid_at',
            'created_at',
        ]


# ---------------------------------------------------------------------------
# Pathway & Assessment Serializers (Screens 8, 9, 10)
# ---------------------------------------------------------------------------

class SelectPathwaySerializer(serializers.Serializer):
    pathway_id = serializers.IntegerField(required=False)
    pathway_slug = serializers.SlugField(required=False)

    def validate(self, attrs):
        if not attrs.get('pathway_id') and not attrs.get('pathway_slug'):
            raise serializers.ValidationError('Provide either pathway_id or pathway_slug.')
        return attrs


class AssessmentOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssessmentOption
        fields = ['id', 'option_text', 'order']


class AssessmentQuestionSerializer(serializers.ModelSerializer):
    options = AssessmentOptionSerializer(many=True, read_only=True)
    selected_option_ids = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentQuestion
        fields = [
            'id',
            'step_number',
            'question_text',
            'video_url',
            'video_thumbnail_url',
            'allow_multiple',
            'options',
            'selected_option_ids',
        ]

    def get_selected_option_ids(self, obj):
        saved_map = self.context.get('saved_answers_map', {})
        return saved_map.get(obj.id, [])


class AssessmentStepAnswerSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    selected_option_ids = serializers.ListField(
        child=serializers.IntegerField(),
        allow_empty=False,
    )


class AssessmentBulkSubmitSerializer(serializers.Serializer):
    answers = AssessmentStepAnswerSerializer(many=True, required=False)


class AssessmentReportSerializer(serializers.ModelSerializer):
    pathway_title = serializers.CharField(source='pathway.title', read_only=True, default='')

    class Meta:
        model = UserAssessmentSubmission
        fields = [
            'id',
            'status',
            'readiness_score',
            'key_strengths',
            'skill_gaps',
            'recommended_next_steps',
            'pathway_title',
            'completed_at',
        ]


class AssessmentDetailedReportSerializer(serializers.ModelSerializer):
    pathway_title = serializers.CharField(source='pathway.title', read_only=True, default='')

    class Meta:
        model = UserAssessmentSubmission
        fields = [
            'id',
            'status',
            'readiness_score',
            'key_strengths',
            'skill_gaps',
            'recommended_next_steps',
            'detailed_breakdown',
            'pathway_title',
            'completed_at',
        ]


# ---------------------------------------------------------------------------
# Journey, Studies, Tasks & Tools Serializers (Screens 11 & 12)
# ---------------------------------------------------------------------------

class StudySessionSerializer(serializers.ModelSerializer):
    month_number = serializers.IntegerField(source='journey_month.month_number', read_only=True)
    month_title = serializers.CharField(source='journey_month.title', read_only=True)
    status = serializers.SerializerMethodField()
    progress_percent = serializers.SerializerMethodField()

    class Meta:
        model = StudySession
        fields = [
            'id',
            'month_number',
            'month_title',
            'session_number',
            'title',
            'description',
            'video_url',
            'content_markdown',
            'duration_minutes',
            'xp_reward',
            'is_weekly_focus',
            'status',
            'progress_percent',
        ]

    def _get_prog(self, obj):
        prog_map = self.context.get('session_progress_map')
        if prog_map is not None:
            return prog_map.get(obj.id)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return UserSessionProgress.objects.filter(user=request.user, session=obj).first()
        return None

    def get_status(self, obj):
        prog = self._get_prog(obj)
        return prog.status if prog else 'not_started'

    def get_progress_percent(self, obj):
        prog = self._get_prog(obj)
        return prog.progress_percent if prog else 0


class UpdateSessionProgressSerializer(serializers.Serializer):
    progress_percent = serializers.IntegerField(min_value=0, max_value=100, default=100)
    status = serializers.ChoiceField(
        choices=['not_started', 'in_progress', 'completed'],
        required=False,
    )


class JourneyTaskSerializer(serializers.ModelSerializer):
    month_number = serializers.IntegerField(source='journey_month.month_number', read_only=True)
    month_title = serializers.CharField(source='journey_month.title', read_only=True)
    is_completed = serializers.SerializerMethodField()
    submission_note = serializers.SerializerMethodField()
    submission_url = serializers.SerializerMethodField()

    class Meta:
        model = JourneyTask
        fields = [
            'id',
            'month_number',
            'month_title',
            'session_id',
            'title',
            'description',
            'xp_reward',
            'order',
            'is_completed',
            'submission_note',
            'submission_url',
        ]

    def _get_prog(self, obj):
        prog_map = self.context.get('task_progress_map')
        if prog_map is not None:
            return prog_map.get(obj.id)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return UserTaskProgress.objects.filter(user=request.user, task=obj).first()
        return None

    def get_is_completed(self, obj):
        prog = self._get_prog(obj)
        return prog.is_completed if prog else False

    def get_submission_note(self, obj):
        prog = self._get_prog(obj)
        return prog.submission_note if prog else ''

    def get_submission_url(self, obj):
        prog = self._get_prog(obj)
        return prog.submission_url if prog else ''


class CompleteTaskSerializer(serializers.Serializer):
    is_completed = serializers.BooleanField(default=True)
    submission_note = serializers.CharField(required=False, allow_blank=True, default='')
    submission_url = serializers.URLField(required=False, allow_blank=True, default='')


class CareerToolSerializer(serializers.ModelSerializer):
    class Meta:
        model = CareerTool
        fields = ['id', 'name', 'slug', 'description', 'icon', 'is_ai_powered', 'order']


class UserCVDocumentSerializer(serializers.ModelSerializer):
    badge_label = serializers.SerializerMethodField()
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = UserCVDocument
        fields = [
            'id',
            'title',
            'headline',
            'summary',
            'skills',
            'education',
            'experience',
            'projects',
            'pdf_file',
            'pdf_url',
            'is_ai_verified',
            'badge_label',
            'ai_score',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'is_ai_verified', 'ai_score', 'created_at', 'updated_at']

    def get_badge_label(self, obj):
        return 'Verified AI' if obj.is_ai_verified else 'Draft'

    def get_pdf_url(self, obj):
        if obj.pdf_file:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.pdf_file.url) if request else obj.pdf_file.url
        return None


# ---------------------------------------------------------------------------
# Community / Social Serializers (Screen 13)
# ---------------------------------------------------------------------------

class AuthorBriefSerializer(serializers.ModelSerializer):
    first_name = serializers.ReadOnlyField()
    initials = serializers.ReadOnlyField()
    level_badge = serializers.ReadOnlyField()
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'full_name',
            'first_name',
            'initials',
            'avatar_url',
            'avatar_bg_color',
            'level_badge',
        ]

    def get_avatar_url(self, obj):
        if obj.avatar:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.avatar.url) if request else obj.avatar.url
        return None


class CommunityStorySerializer(serializers.ModelSerializer):
    user = AuthorBriefSerializer(read_only=True)
    media_url = serializers.SerializerMethodField()
    time_ago = serializers.SerializerMethodField()

    class Meta:
        model = CommunityStory
        fields = [
            'id',
            'user',
            'caption',
            'media_image',
            'media_url',
            'ring_bg_color',
            'time_ago',
            'expires_at',
            'created_at',
        ]
        read_only_fields = ['id', 'user', 'expires_at', 'created_at']

    def get_media_url(self, obj):
        if obj.media_image:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.media_image.url) if request else obj.media_image.url
        return None

    def get_time_ago(self, obj):
        return humanize_time_ago(obj.created_at)


class AttachedCVBriefSerializer(serializers.ModelSerializer):
    badge_label = serializers.SerializerMethodField()

    class Meta:
        model = UserCVDocument
        fields = ['id', 'title', 'headline', 'is_ai_verified', 'badge_label', 'ai_score']

    def get_badge_label(self, obj):
        return 'Verified AI' if obj.is_ai_verified else 'Draft'


class PostCommentSerializer(serializers.ModelSerializer):
    author = AuthorBriefSerializer(read_only=True)
    time_ago = serializers.SerializerMethodField()

    class Meta:
        model = PostComment
        fields = ['id', 'post', 'author', 'content', 'time_ago', 'created_at']
        read_only_fields = ['id', 'post', 'author', 'created_at']

    def get_time_ago(self, obj):
        return humanize_time_ago(obj.created_at)


class CommunityPostSerializer(serializers.ModelSerializer):
    author = AuthorBriefSerializer(read_only=True)
    attached_cv = AttachedCVBriefSerializer(read_only=True)
    attached_cv_id = serializers.PrimaryKeyRelatedField(
        queryset=UserCVDocument.objects.all(),
        source='attached_cv',
        write_only=True,
        required=False,
        allow_null=True,
    )
    image_url = serializers.SerializerMethodField()
    time_ago = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()
    is_bookmarked = serializers.SerializerMethodField()

    class Meta:
        model = CommunityPost
        fields = [
            'id',
            'author',
            'content',
            'image',
            'image_url',
            'attached_cv',
            'attached_cv_id',
            'likes_count',
            'comments_count',
            'shares_count',
            'is_liked',
            'is_bookmarked',
            'is_pinned',
            'time_ago',
            'created_at',
        ]
        read_only_fields = [
            'id',
            'author',
            'likes_count',
            'comments_count',
            'shares_count',
            'is_pinned',
            'created_at',
        ]

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.image.url) if request else obj.image.url
        return None

    def get_time_ago(self, obj):
        return humanize_time_ago(obj.created_at)

    def get_is_liked(self, obj):
        liked_ids = self.context.get('liked_post_ids')
        if liked_ids is not None:
            return obj.id in liked_ids
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return obj.likes.filter(user=request.user).exists()
        return False

    def get_is_bookmarked(self, obj):
        bookmarked_ids = self.context.get('bookmarked_post_ids')
        if bookmarked_ids is not None:
            return obj.id in bookmarked_ids
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return obj.bookmarks.filter(user=request.user).exists()
        return False


# ---------------------------------------------------------------------------
# Notifications & Support Serializers (Screens 1, 2, 11, 13, 14)
# ---------------------------------------------------------------------------

class NotificationSerializer(serializers.ModelSerializer):
    time_ago = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
            'id',
            'title',
            'message',
            'notification_type',
            'is_read',
            'time_ago',
            'created_at',
        ]

    def get_time_ago(self, obj):
        return humanize_time_ago(obj.created_at)


class HelpFAQSerializer(serializers.ModelSerializer):
    class Meta:
        model = HelpFAQ
        fields = ['id', 'question', 'answer', 'category', 'order']


class SupportTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = ['id', 'phone_number', 'subject', 'message', 'status', 'created_at']
        read_only_fields = ['id', 'status', 'created_at']

