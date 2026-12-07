import uuid
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone

from .rbac_registry import (
    ADMIN_PERMISSION_CHOICES,
    DEPARTMENT_CHOICES,
    DEPARTMENT_LABELS,
    ROLE_TYPE_CHOICES,
    VALID_ADMIN_PERMISSIONS,
    expand_permissions,
)


class AdminRole(models.Model):
    """Configurable Role-Based Access Control role for staff dashboard users."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    department = models.CharField(
        max_length=32,
        choices=DEPARTMENT_CHOICES,
        blank=True,
        default='',
        db_index=True,
    )
    role_type = models.CharField(
        max_length=24,
        choices=ROLE_TYPE_CHOICES,
        default='department_staff',
    )
    description = models.CharField(max_length=255, blank=True)
    permissions = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class UserManager(BaseUserManager):
    """Custom manager for phone-number based authentication."""

    def create_user(self, phone_number, country_code='+91', password=None, **extra_fields):
        if not phone_number:
            raise ValueError('Phone number is required.')
        cleaned_phone = ''.join(ch for ch in str(phone_number) if ch.isdigit())
        user = self.model(
            phone_number=cleaned_phone,
            country_code=country_code or '+91',
            **extra_fields,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('is_phone_verified', True)
        extra_fields.setdefault('is_profile_completed', True)
        if not password:
            raise ValueError('Superuser must have a password.')
        return self.create_user(phone_number=phone_number, password=password, **extra_fields)


class Pathway(models.Model):
    """Career progression pathways (Screen 8: Choose Your Pathway)."""

    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    subtitle = models.CharField(max_length=255)
    icon = models.CharField(max_length=60, default='briefcase')
    accent_color = models.CharField(max_length=20, default='#7C3AED')
    order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title


class User(AbstractBaseUser, PermissionsMixin):
    """Custom User model supporting OTP login, Career Pass membership & Journey tracking."""

    username = models.CharField(max_length=150, unique=True, blank=True, null=True)
    country_code = models.CharField(max_length=8, default='+91')
    phone_number = models.CharField(max_length=15, unique=True, db_index=True)
    full_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    place = models.CharField(max_length=120, blank=True)
    educational_qualification = models.CharField(max_length=200, blank=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    avatar_bg_color = models.CharField(max_length=20, default='#7C3AED')

    # Gamification / Level badge ("Level 1 • Explorer")
    level = models.PositiveSmallIntegerField(default=1)
    level_title = models.CharField(max_length=60, default='Explorer')
    xp_points = models.PositiveIntegerField(default=0)

    # Onboarding & Membership state
    is_phone_verified = models.BooleanField(default=False)
    is_profile_completed = models.BooleanField(default=False)
    is_member = models.BooleanField(default=False)
    career_pass_id = models.CharField(max_length=32, unique=True, blank=True, null=True)
    membership_activated_at = models.DateTimeField(blank=True, null=True)
    journey_started_at = models.DateTimeField(blank=True, null=True)

    selected_pathway = models.ForeignKey(
        Pathway,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='users',
    )
    is_assessment_completed = models.BooleanField(default=False)

    # Preferences (Screen 14: Profile Notifications toggle)
    notifications_enabled = models.BooleanField(default=True)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    department = models.CharField(
        max_length=32,
        choices=DEPARTMENT_CHOICES,
        blank=True,
        default='',
        db_index=True,
    )
    admin_role = models.ForeignKey(
        'AdminRole',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='staff_users',
    )
    custom_permissions = models.JSONField(default=dict, blank=True)
    assigned_pathway = models.ForeignKey(
        Pathway,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='assigned_staff',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'phone_number'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.full_name or 'User'} ({self.country_code}{self.phone_number})"

    @property
    def first_name(self):
        if self.full_name:
            return self.full_name.strip().split()[0]
        return 'Explorer'

    @property
    def initials(self):
        if not self.full_name:
            return 'SY'
        parts = [p for p in self.full_name.strip().split() if p]
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return parts[0][:2].upper()

    @property
    def avatar_text_color(self) -> str:
        """Returns dark readable text for light pastel hex backgrounds, white for dark backgrounds."""
        raw = (self.avatar_bg_color or '#7C3AED').strip().lstrip('#')
        if len(raw) == 3:
            raw = ''.join(ch * 2 for ch in raw)
        if len(raw) == 6:
            try:
                r = int(raw[0:2], 16)
                g = int(raw[2:4], 16)
                b = int(raw[4:6], 16)
                brightness = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
                return '#1E1B4B' if brightness >= 0.62 else '#FFFFFF'
            except ValueError:
                pass
        return '#FFFFFF'

    @property
    def level_badge(self):
        return f"Level {self.level} • {self.level_title}"

    @property
    def formatted_phone(self):
        return f"{self.country_code} {self.phone_number}"

    @property
    def onboarding_step(self):
        if not self.is_profile_completed:
            return 'register_profile'
        if not self.is_member:
            return 'membership_payment'
        if not self.selected_pathway_id:
            return 'choose_pathway'
        if not self.is_assessment_completed:
            return 'initial_assessment'
        return 'completed'

    def activate_membership(self):
        now = timezone.now()
        self.is_member = True
        if not self.membership_activated_at:
            self.membership_activated_at = now
        if not self.journey_started_at:
            self.journey_started_at = now
        if not self.career_pass_id:
            self.career_pass_id = f"SYN-{now.year}-{uuid.uuid4().hex[:6].upper()}"
        self.save(
            update_fields=[
                'is_member',
                'membership_activated_at',
                'journey_started_at',
                'career_pass_id',
                'updated_at',
            ]
        )

    def add_xp(self, points):
        self.xp_points += max(0, int(points))
        # Simple level progression every 250 XP
        new_level = 1 + (self.xp_points // 250)
        titles = {
            1: 'Explorer',
            2: 'Builder',
            3: 'Achiever',
            4: 'Specialist',
            5: 'Innovator',
            6: 'Leader',
        }
        self.level = new_level
        self.level_title = titles.get(new_level, 'Master')
        self.save(update_fields=['xp_points', 'level', 'level_title', 'updated_at'])

    @property
    def effective_department(self) -> str:
        """Resolves department from active assigned role first, then user's department field."""
        if not self.is_active or self.is_superuser or not self.is_staff:
            return ''
        if self.admin_role_id and self.admin_role and self.admin_role.is_active and self.admin_role.department:
            return self.admin_role.department
        return self.department or ''

    def can_access_department(self, dept_slug: str) -> bool:
        if not self.is_active:
            return False
        if self.is_superuser:
            return True
        if not self.is_staff or not dept_slug:
            return False
        return self.effective_department == dept_slug

    def get_admin_permissions(self) -> set:
        """Returns effective dashboard permissions for this user (revoke overrides grant)."""
        if not self.is_active:
            return set()
        if self.is_superuser:
            return set(VALID_ADMIN_PERMISSIONS)
        if not self.is_staff:
            return set()

        if self.admin_role_id and self.admin_role and self.admin_role.is_active:
            base = expand_permissions(self.admin_role.permissions or [])
        elif self.department:
            base = set()
        else:
            # Safe transition fallback for legacy unassigned staff: Overview read-only only
            base = {'overview.view'}

        raw_custom = self.custom_permissions if isinstance(self.custom_permissions, dict) else {}
        grants = expand_permissions(raw_custom.get('grant') or [])
        revokes = expand_permissions(raw_custom.get('revoke') or [])
        return ((base - revokes) | (grants - revokes)) & VALID_ADMIN_PERMISSIONS

    def has_admin_perm(self, perm_code: str) -> bool:
        if not self.is_active:
            return False
        if self.is_superuser:
            return True
        return perm_code in self.get_admin_permissions()

    @property
    def must_change_password(self) -> bool:
        """Read-only flag stored in custom_permissions metadata; never interpreted as a permission."""
        if not isinstance(self.custom_permissions, dict):
            return False
        return bool(self.custom_permissions.get('must_change_password', False))

    def set_must_change_password(self, required: bool, save: bool = True) -> None:
        """Safely sets/clears must_change_password without overwriting existing custom_permissions keys."""
        if self.custom_permissions is None:
            data = {}
        elif isinstance(self.custom_permissions, dict):
            data = dict(self.custom_permissions)
        else:
            raise ValueError('Unexpected non-dict structure in User.custom_permissions; refusing to overwrite.')
        if required:
            data['must_change_password'] = True
        else:
            data.pop('must_change_password', None)
        self.custom_permissions = data
        if save:
            self.save(update_fields=['custom_permissions', 'updated_at'])

    def get_admin_role_label(self) -> str:
        if self.is_superuser:
            return 'Super Admin'
        dept = self.effective_department
        dept_label = DEPARTMENT_LABELS.get(dept, dept)
        if self.admin_role_id and self.admin_role:
            return f"{self.admin_role.name} ({dept_label})" if dept_label else self.admin_role.name
        if self.is_staff:
            return f"Department Staff ({dept_label})" if dept_label else 'Staff (Unassigned)'
        return 'Member'


class OTPVerification(models.Model):
    """4-digit phone OTP verification records (Screens 1, 2 & 14 phone edit)."""

    PURPOSE_CHOICES = (
        ('auth', 'Login / Signup'),
        ('change_phone', 'Change Phone Number'),
    )

    country_code = models.CharField(max_length=8, default='+91')
    phone_number = models.CharField(max_length=15, db_index=True)
    otp_code = models.CharField(max_length=6)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default='auth')
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='phone_change_otps',
    )
    is_verified = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['phone_number', 'purpose', '-created_at']),
        ]

    def is_expired(self):
        return timezone.now() > self.expires_at

    def __str__(self):
        return f"{self.country_code}{self.phone_number} - {self.otp_code} ({self.purpose})"


class MembershipPlan(models.Model):
    """Membership fee & benefit details (Screens 4 & 5: Become a Member ₹340)."""

    name = models.CharField(max_length=120, default='Become a Member')
    slug = models.SlugField(max_length=80, unique=True, default='synentry-career-pass')
    subtitle = models.CharField(
        max_length=255,
        default='Unlock membership benefits by completing your registration.',
    )
    fee_inr = models.DecimalField(max_digits=10, decimal_places=2, default=340.00)
    currency = models.CharField(max_length=10, default='INR')
    benefits = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} (₹{self.fee_inr})"


class MembershipPayment(models.Model):
    """Razorpay order & payment tracking (Screens 4, 5, 6, 7)."""

    STATUS_CHOICES = (
        ('created', 'Created'),
        ('paid', 'Paid'),
        ('cancelled', 'Cancelled'),
        ('failed', 'Failed'),
    )
    METHOD_CHOICES = (
        ('', 'Unspecified'),
        ('upi', 'UPI'),
        ('card', 'Card'),
        ('netbanking', 'Net Banking'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='payments',
    )
    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=340.00)
    currency = models.CharField(max_length=10, default='INR')
    razorpay_order_id = models.CharField(max_length=100, unique=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=255, blank=True, null=True)
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES, blank=True, default='')
    payment_method_detail = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='created')
    failure_reason = models.CharField(max_length=255, blank=True)
    paid_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.phone_number} - {self.razorpay_order_id} ({self.status})"


class AssessmentQuestion(models.Model):
    """Initial Assessment questions with optional video prompt (Screen 9)."""

    pathway = models.ForeignKey(
        Pathway,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='assessment_questions',
        help_text='Leave blank to show this question for all pathways.',
    )
    step_number = models.PositiveSmallIntegerField(default=1)
    question_text = models.CharField(max_length=500)
    video_url = models.URLField(blank=True)
    video_thumbnail_url = models.URLField(blank=True)
    allow_multiple = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['step_number', 'id']

    def __str__(self):
        return f"Step {self.step_number}: {self.question_text[:60]}"


class AssessmentOption(models.Model):
    """Selectable answers for each Initial Assessment question."""

    question = models.ForeignKey(
        AssessmentQuestion,
        on_delete=models.CASCADE,
        related_name='options',
    )
    option_text = models.CharField(max_length=255)
    score_weight = models.PositiveSmallIntegerField(default=20)
    strength_tag = models.CharField(max_length=80, default='Problem Solving')
    skill_gap_tag = models.CharField(max_length=80, default='Industry Exposure')
    recommended_step_tag = models.CharField(max_length=80, default='Projects')
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.option_text


class UserAssessmentSubmission(models.Model):
    """User's assessment session and computed Readiness Report (Screens 9 & 10)."""

    STATUS_CHOICES = (
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='assessments',
    )
    pathway = models.ForeignKey(
        Pathway,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='in_progress')
    current_step = models.PositiveSmallIntegerField(default=1)
    readiness_score = models.PositiveSmallIntegerField(default=0)
    key_strengths = models.JSONField(default=list)
    skill_gaps = models.JSONField(default=list)
    recommended_next_steps = models.JSONField(default=list)
    detailed_breakdown = models.JSONField(default=dict)
    completed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.phone_number} - {self.readiness_score}% ({self.status})"


class UserAssessmentAnswer(models.Model):
    """Saved option(s) per question in an assessment submission."""

    submission = models.ForeignKey(
        UserAssessmentSubmission,
        on_delete=models.CASCADE,
        related_name='answers',
    )
    question = models.ForeignKey(AssessmentQuestion, on_delete=models.CASCADE)
    selected_options = models.ManyToManyField(AssessmentOption, related_name='user_answers')
    answered_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('submission', 'question')


class JourneyMonth(models.Model):
    """6-Month Career Journey Milestones (Screens 11 & 12)."""

    pathway = models.ForeignKey(
        Pathway,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='journey_months',
        help_text='Leave blank for core 6-month curriculum shared across pathways.',
    )
    month_number = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=150)
    short_title = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    unlock_offset_days = models.PositiveSmallIntegerField(
        default=0,
        help_text='Days from journey_started_at until this month unlocks (e.g., 0, 19, 39, 49, 69, 149).',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['month_number', 'id']

    def __str__(self):
        return self.title


class StudySession(models.Model):
    """Weekly study sessions inside a Journey Month (Screen 11: THIS WEEK'S FOCUS & Studies)."""

    journey_month = models.ForeignKey(
        JourneyMonth,
        on_delete=models.CASCADE,
        related_name='sessions',
    )
    session_number = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=160)
    description = models.TextField()
    video_url = models.URLField(blank=True)
    content_markdown = models.TextField(blank=True)
    duration_minutes = models.PositiveSmallIntegerField(default=20)
    xp_reward = models.PositiveSmallIntegerField(default=50)
    is_weekly_focus = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['journey_month__month_number', 'session_number', 'id']

    def __str__(self):
        return f"M{self.journey_month.month_number} - {self.title}"


class UserSessionProgress(models.Model):
    """Tracks user progress through StudySessions."""

    STATUS_CHOICES = (
        ('not_started', 'Not Started'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='session_progress',
    )
    session = models.ForeignKey(
        StudySession,
        on_delete=models.CASCADE,
        related_name='user_progress',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='not_started')
    progress_percent = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'session')


class JourneyTask(models.Model):
    """Actionable tasks inside each Journey Month (Screen 11: Tasks)."""

    journey_month = models.ForeignKey(
        JourneyMonth,
        on_delete=models.CASCADE,
        related_name='tasks',
    )
    session = models.ForeignKey(
        StudySession,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='tasks',
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    xp_reward = models.PositiveSmallIntegerField(default=25)
    order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['journey_month__month_number', 'order', 'id']

    def __str__(self):
        return self.title


class UserTaskProgress(models.Model):
    """Tracks task completion per user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='task_progress',
    )
    task = models.ForeignKey(
        JourneyTask,
        on_delete=models.CASCADE,
        related_name='user_progress',
    )
    is_completed = models.BooleanField(default=False)
    submission_note = models.TextField(blank=True)
    submission_url = models.URLField(blank=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'task')


class CareerTool(models.Model):
    """Career tools directory (Screen 11: Tools quick action)."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.CharField(max_length=255)
    icon = models.CharField(max_length=60, default='sparkles')
    is_ai_powered = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.name


class UserCVDocument(models.Model):
    """AI-verified CV documents created with Synentry Tools & shareable in Community (Screen 13)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='cv_documents',
    )
    title = models.CharField(max_length=150, default='My CV 2026')
    headline = models.CharField(max_length=200, blank=True)
    summary = models.TextField(blank=True)
    skills = models.JSONField(default=list)
    education = models.JSONField(default=list)
    experience = models.JSONField(default=list)
    projects = models.JSONField(default=list)
    pdf_file = models.FileField(upload_to='cvs/', blank=True, null=True)
    is_ai_verified = models.BooleanField(default=True)
    ai_score = models.PositiveSmallIntegerField(default=90)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f"{self.title} ({self.user.full_name or self.user.phone_number})"


class CommunityStory(models.Model):
    """Top horizontal stories / member highlights row in Community (Screen 13)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='stories',
    )
    caption = models.CharField(max_length=255, blank=True)
    media_image = models.ImageField(upload_to='stories/', blank=True, null=True)
    ring_bg_color = models.CharField(max_length=20, default='#FEF3C7')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Story by {self.user.full_name or self.user.phone_number}"


class UserFollow(models.Model):
    """Social graph for Community 'Following' tab (Screen 13)."""

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='following_relations',
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='follower_relations',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('follower', 'following')


class CommunityPost(models.Model):
    """Community feed posts with likes, comments, shares, bookmarks & CV cards (Screen 13)."""

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='community_posts',
    )
    content = models.TextField()
    image = models.ImageField(upload_to='community_posts/', blank=True, null=True)
    attached_cv = models.ForeignKey(
        UserCVDocument,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='shared_posts',
    )
    likes_count = models.PositiveIntegerField(default=0)
    comments_count = models.PositiveIntegerField(default=0)
    shares_count = models.PositiveIntegerField(default=0)
    is_pinned = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_pinned', '-created_at']

    def __str__(self):
        return f"Post #{self.id} by {self.author.full_name or self.author.phone_number}"


class PostLike(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='post_likes',
    )
    post = models.ForeignKey(
        CommunityPost,
        on_delete=models.CASCADE,
        related_name='likes',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'post')


class PostComment(models.Model):
    post = models.ForeignKey(
        CommunityPost,
        on_delete=models.CASCADE,
        related_name='comments',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='post_comments',
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class PostBookmark(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bookmarked_posts',
    )
    post = models.ForeignKey(
        CommunityPost,
        on_delete=models.CASCADE,
        related_name='bookmarks',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'post')


class Notification(models.Model):
    """In-app notifications (Bell icon on Home & Community, toggle on Profile)."""

    TYPE_CHOICES = (
        ('session', 'Session Reminder'),
        ('journey', 'Journey Update'),
        ('community', 'Community Activity'),
        ('payment', 'Membership & Billing'),
        ('system', 'System'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    notification_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='system')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class HelpFAQ(models.Model):
    """FAQs for the '? Help' button on Auth & Membership screens."""

    question = models.CharField(max_length=255)
    answer = models.TextField()
    category = models.CharField(max_length=60, default='General')
    order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.question


class SupportTicket(models.Model):
    """Support / Help requests from users or prospective members."""

    STATUS_CHOICES = (
        ('open', 'Open'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='support_tickets',
    )
    phone_number = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class AuditLogQuerySet(models.QuerySet):
    """Prevents bulk modification or deletion of audit history."""

    def update(self, **kwargs):
        raise PermissionDenied('Audit logs are immutable and cannot be modified.')

    def delete(self):
        raise PermissionDenied('Audit logs are immutable and cannot be deleted.')


class AuditLog(models.Model):
    """Immutable audit trail for administrative actions, moderation, roles, and exports."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='audit_logs',
    )
    actor_identifier = models.CharField(max_length=150)
    actor_role = models.CharField(max_length=100, blank=True, default='')
    action = models.CharField(max_length=60, db_index=True)
    module = models.CharField(max_length=40, db_index=True)
    target_type = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    target_repr = models.CharField(max_length=255, blank=True)
    summary = models.CharField(max_length=500)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['module', 'action', '-created_at']),
        ]

    def __str__(self):
        return f"[{self.module}] {self.action} by {self.actor_identifier}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionDenied('Audit logs are immutable and cannot be modified.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied('Audit logs are immutable and cannot be deleted.')
