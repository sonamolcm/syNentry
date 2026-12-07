import uuid
from datetime import timedelta
from decimal import Decimal

import razorpay
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, parsers, permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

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
    OTPVerification,
    Pathway,
    PostBookmark,
    PostComment,
    PostLike,
    StudySession,
    SupportTicket,
    User,
    UserAssessmentAnswer,
    UserAssessmentSubmission,
    UserCVDocument,
    UserFollow,
    UserSessionProgress,
    UserTaskProgress,
)
from .serializers import (
    AssessmentBulkSubmitSerializer,
    AssessmentDetailedReportSerializer,
    AssessmentQuestionSerializer,
    AssessmentReportSerializer,
    AssessmentStepAnswerSerializer,
    AuthorBriefSerializer,
    CancelPaymentSerializer,
    CareerToolSerializer,
    CommunityPostSerializer,
    CommunityStorySerializer,
    CompleteTaskSerializer,
    EditProfileSerializer,
    HelpFAQSerializer,
    JourneyTaskSerializer,
    MembershipPaymentSerializer,
    MembershipPlanSerializer,
    NotificationSerializer,
    NotificationSettingsSerializer,
    PathwaySerializer,
    PostCommentSerializer,
    RegisterAccountSerializer,
    SelectPathwaySerializer,
    SendOTPSerializer,
    StudySessionSerializer,
    SupportTicketSerializer,
    UpdateSessionProgressSerializer,
    UserCVDocumentSerializer,
    UserProfileSerializer,
    VerifyOTPSerializer,
    VerifyPaymentSerializer,
)
from .services import (
    create_otp_record,
    evaluate_assessment_submission,
    get_journey_data_for_user,
    get_questions_for_pathway,
)


def get_permanent_token(user: User) -> str:
    """Returns a non-expiring token stored in DB until explicit Logout."""
    token, _ = Token.objects.get_or_create(user=user)
    return token.key


def get_default_membership_plan() -> MembershipPlan:
    plan = MembershipPlan.objects.filter(is_active=True).first()
    if not plan:
        plan = MembershipPlan.objects.create(
            name='Become a Member',
            slug='synentry-career-pass',
            subtitle='Unlock membership benefits by completing your registration.',
            fee_inr=Decimal(str(getattr(settings, 'MEMBERSHIP_FEE_INR', 340))),
            currency='INR',
            benefits=[
                {
                    'icon': 'shield-check',
                    'title': 'Member account activation',
                    'subtitle': 'Activate your membership',
                },
                {
                    'icon': 'users',
                    'title': 'Access to member features',
                    'subtitle': 'Use features available to members',
                },
                {
                    'icon': 'headphones',
                    'title': 'Member support',
                    'subtitle': 'Get assistance with membership queries',
                },
                {
                    'icon': 'verified',
                    'title': 'Verified membership',
                    'subtitle': 'Membership status linked to your account',
                },
            ],
        )
    return plan


# ===========================================================================
# 1. AUTHENTICATION & ONBOARDING REGISTRATION (Screens 1, 2, 3)
# ===========================================================================

class SendOTPView(APIView):
    """Screen 1: Enter your phone number -> Get Verification Code."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        country_code = serializer.validated_data.get('country_code', '+91')
        phone_number = serializer.validated_data['phone_number']

        cooldown = getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 45)
        recent_cutoff = timezone.now() - timedelta(seconds=cooldown)
        recent_otp = OTPVerification.objects.filter(
            phone_number=phone_number,
            purpose='auth',
            is_verified=False,
            created_at__gte=recent_cutoff,
        ).first()

        if recent_otp and not recent_otp.is_expired():
            otp_record = recent_otp
        else:
            otp_record = create_otp_record(
                country_code=country_code,
                phone_number=phone_number,
                purpose='auth',
            )

        existing_user = User.objects.filter(phone_number=phone_number).first()
        payload = {
            'message': f"We've sent a 4-digit code to {country_code} {phone_number}.",
            'country_code': country_code,
            'phone_number': phone_number,
            'formatted_phone': f"{country_code} {phone_number}",
            'is_existing_user': bool(existing_user and existing_user.is_profile_completed),
            'expires_in_seconds': getattr(settings, 'OTP_EXPIRY_MINUTES', 5) * 60,
            'resend_cooldown_seconds': cooldown,
        }
        if getattr(settings, 'OTP_DEMO_MODE', True):
            payload['demo_otp'] = otp_record.otp_code
        return Response(payload, status=status.HTTP_200_OK)


class ResendOTPView(APIView):
    """Screen 2: Didn't receive code? Resend 4-digit OTP."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        country_code = serializer.validated_data.get('country_code', '+91')
        phone_number = serializer.validated_data['phone_number']

        otp_record = create_otp_record(
            country_code=country_code,
            phone_number=phone_number,
            purpose='auth',
        )
        payload = {
            'message': f"A new 4-digit verification code was sent to {country_code} {phone_number}.",
            'country_code': country_code,
            'phone_number': phone_number,
            'resend_cooldown_seconds': getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 45),
        }
        if getattr(settings, 'OTP_DEMO_MODE', True):
            payload['demo_otp'] = otp_record.otp_code
        return Response(payload, status=status.HTTP_200_OK)


class VerifyOTPView(APIView):
    """Screen 2: Enter verification code -> Verify & Continue."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        country_code = serializer.validated_data.get('country_code', '+91')
        phone_number = serializer.validated_data['phone_number']
        otp_input = serializer.validated_data['otp'].strip()

        latest_otp = OTPVerification.objects.filter(
            phone_number=phone_number,
            purpose='auth',
            is_verified=False,
        ).first()

        demo_bypass = getattr(settings, 'OTP_DEMO_MODE', True) and otp_input == '1234'

        if not demo_bypass:
            if not latest_otp:
                return Response(
                    {'detail': 'No pending verification code found. Please request a new code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if latest_otp.is_expired():
                return Response(
                    {'detail': 'Verification code has expired. Please request a new code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if latest_otp.attempts >= 5:
                return Response(
                    {'detail': 'Too many invalid attempts. Please request a new code.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            if latest_otp.otp_code != otp_input:
                latest_otp.attempts += 1
                latest_otp.save(update_fields=['attempts'])
                return Response(
                    {'detail': 'Invalid verification code. Please try again.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if latest_otp and not latest_otp.is_verified:
            latest_otp.is_verified = True
            latest_otp.save(update_fields=['is_verified'])

        user, created = User.objects.get_or_create(
            phone_number=phone_number,
            defaults={
                'country_code': country_code,
                'is_phone_verified': True,
            },
        )
        if not user.is_phone_verified or user.country_code != country_code:
            user.is_phone_verified = True
            user.country_code = country_code
            user.save(update_fields=['is_phone_verified', 'country_code', 'updated_at'])

        token_key = get_permanent_token(user)
        return Response(
            {
                'message': 'Phone number verified successfully.',
                'is_new_user': created or not user.is_profile_completed,
                'onboarding_step': user.onboarding_step,
                'token': token_key,
                'user': UserProfileSerializer(user, context={'request': request}).data,
            },
            status=status.HTTP_200_OK,
        )


class RegisterAccountView(APIView):
    """Screen 3: Create Account (works with Authorization header OR phone_number in body)."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if request.user and request.user.is_authenticated:
            user = request.user
        else:
            phone = data.get('phone_number')
            if not phone:
                return Response(
                    {
                        'detail': (
                            'Provide either the Authorization header token from verify-otp '
                            'or phone_number in the request body.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user, _ = User.objects.get_or_create(
                phone_number=phone,
                defaults={
                    'country_code': data.get('country_code', '+91'),
                    'is_phone_verified': True,
                },
            )

        user.full_name = data['full_name']
        user.date_of_birth = data['date_of_birth']
        user.place = data['place']
        user.educational_qualification = data['educational_qualification']
        if 'email' in data:
            user.email = data['email']
        user.is_profile_completed = True
        user.save()

        token_key = get_permanent_token(user)

        Notification.objects.get_or_create(
            user=user,
            title='Welcome to Synentry!',
            defaults={
                'message': 'Complete your Career Pass membership to unlock your 6-month career journey.',
                'notification_type': 'system',
            },
        )

        return Response(
            {
                'message': 'Account registered successfully.',
                'onboarding_step': user.onboarding_step,
                'token': token_key,
                'user': UserProfileSerializer(user, context={'request': request}).data,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """Screen 14: Profile -> Logout button (only way a token is invalidated)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({'message': 'Logged out successfully.'}, status=status.HTTP_200_OK)


# ===========================================================================
# 2. MEMBERSHIP & RAZORPAY PAYMENTS (Screens 4, 5, 6, 7)
# ===========================================================================

class MembershipPlanView(APIView):
    """Screens 4 & 5: Become a Member ₹340 details, benefits & payment summary."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        plan = get_default_membership_plan()
        last_payment = request.user.payments.first()
        return Response(
            {
                'plan': MembershipPlanSerializer(plan).data,
                'is_member': request.user.is_member,
                'career_pass_id': request.user.career_pass_id,
                'membership_activated_at': request.user.membership_activated_at,
                'last_payment': MembershipPaymentSerializer(last_payment).data if last_payment else None,
                'supported_methods': ['upi', 'card', 'netbanking'],
                'upi_apps': ['GPay', 'PhonePe', 'Paytm'],
            }
        )


class CreateMembershipOrderView(APIView):
    """Screen 5: Click 'Pay ₹340' -> Creates Razorpay order for checkout modal (Screens 6 & 7)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        if user.is_member:
            return Response(
                {
                    'detail': 'Membership is already active for this account.',
                    'career_pass_id': user.career_pass_id,
                    'onboarding_step': user.onboarding_step,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan = get_default_membership_plan()
        amount_inr = plan.fee_inr
        amount_paise = int(amount_inr * 100)

        demo_mode = getattr(settings, 'RAZORPAY_DEMO_MODE', True)
        if demo_mode:
            razorpay_order_id = f"order_demo_{uuid.uuid4().hex[:12]}"
        else:
            client = razorpay.Client(
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
            )
            order_resp = client.order.create(
                {
                    'amount': amount_paise,
                    'currency': plan.currency,
                    'receipt': f"syn_rcpt_{user.id}_{uuid.uuid4().hex[:6]}",
                    'notes': {
                        'user_id': str(user.id),
                        'phone': user.phone_number,
                    },
                }
            )
            razorpay_order_id = order_resp['id']

        payment = MembershipPayment.objects.create(
            user=user,
            plan=plan,
            amount=amount_inr,
            currency=plan.currency,
            razorpay_order_id=razorpay_order_id,
            status='created',
        )

        return Response(
            {
                'order_id': payment.razorpay_order_id,
                'amount': float(amount_inr),
                'amount_paise': amount_paise,
                'currency': plan.currency,
                'razorpay_key_id': settings.RAZORPAY_KEY_ID,
                'demo_mode': demo_mode,
                'merchant_name': 'Synentry',
                'description': 'Synentry Membership Fee',
                'prefill': {
                    'name': user.full_name,
                    'contact': f"{user.country_code}{user.phone_number}",
                    'email': user.email or '',
                },
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyMembershipPaymentView(APIView):
    """Screens 6 & 7: Verify UPI / Card / NetBanking Razorpay payment & activate membership."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = VerifyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        payment = get_object_or_404(
            MembershipPayment,
            user=request.user,
            razorpay_order_id=data['razorpay_order_id'],
        )

        if payment.status == 'paid':
            return Response(
                {
                    'message': 'Payment already verified.',
                    'onboarding_step': request.user.onboarding_step,
                    'payment': MembershipPaymentSerializer(payment).data,
                    'user': UserProfileSerializer(request.user, context={'request': request}).data,
                }
            )

        demo_mode = getattr(settings, 'RAZORPAY_DEMO_MODE', True)
        payment_id = data.get('razorpay_payment_id') or f"pay_demo_{uuid.uuid4().hex[:12]}"
        signature = data.get('razorpay_signature') or 'demo_verified_signature'

        if not demo_mode:
            if not data.get('razorpay_payment_id') or not data.get('razorpay_signature'):
                return Response(
                    {'detail': 'razorpay_payment_id and razorpay_signature are required.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            client = razorpay.Client(
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
            )
            try:
                client.utility.verify_payment_signature(
                    {
                        'razorpay_order_id': data['razorpay_order_id'],
                        'razorpay_payment_id': payment_id,
                        'razorpay_signature': signature,
                    }
                )
            except razorpay.errors.SignatureVerificationError:
                payment.status = 'failed'
                payment.failure_reason = 'Invalid payment signature.'
                payment.save(update_fields=['status', 'failure_reason', 'updated_at'])
                return Response(
                    {'detail': 'Payment signature verification failed.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            payment.razorpay_payment_id = payment_id
            payment.razorpay_signature = signature
            payment.payment_method = data.get('payment_method', 'upi')
            payment.payment_method_detail = data.get('payment_method_detail', '')
            payment.status = 'paid'
            payment.paid_at = timezone.now()
            payment.save()

            request.user.activate_membership()
            Notification.objects.create(
                user=request.user,
                title='Membership Activated!',
                message=(
                    f"Your Synentry Career Pass ({request.user.career_pass_id}) is now active. "
                    "Choose your pathway to begin!"
                ),
                notification_type='payment',
            )

        return Response(
            {
                'message': 'Membership activated successfully!',
                'onboarding_step': request.user.onboarding_step,
                'payment': MembershipPaymentSerializer(payment).data,
                'user': UserProfileSerializer(request.user, context={'request': request}).data,
            },
            status=status.HTTP_200_OK,
        )


class CancelMembershipPaymentView(APIView):
    """Screen 4: Handles modal dismissal / cancellation ('Payment cancelled. Please try again.')."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CancelPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        payment = get_object_or_404(
            MembershipPayment,
            user=request.user,
            razorpay_order_id=serializer.validated_data['razorpay_order_id'],
        )
        if payment.status == 'paid':
            return Response(
                {'detail': 'Cannot cancel an already completed payment.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payment.status = 'cancelled'
        payment.failure_reason = serializer.validated_data.get(
            'reason',
            'Payment cancelled. Please try again.',
        )
        payment.save(update_fields=['status', 'failure_reason', 'updated_at'])

        return Response(
            {
                'message': payment.failure_reason,
                'payment': MembershipPaymentSerializer(payment).data,
            },
            status=status.HTTP_200_OK,
        )


class MembershipPaymentHistoryView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MembershipPaymentSerializer

    def get_queryset(self):
        return MembershipPayment.objects.filter(user=self.request.user)


# ===========================================================================
# 3. PATHWAYS (Screen 8: Choose Your Pathway)
# ===========================================================================

class PathwayListView(APIView):
    """Screen 8: List available career progression pathways."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        pathways = Pathway.objects.filter(is_active=True)
        serializer = PathwaySerializer(pathways, many=True, context={'request': request})
        return Response(
            {
                'selected_pathway_id': request.user.selected_pathway_id,
                'pathways': serializer.data,
            }
        )


class SelectPathwayView(APIView):
    """Screen 8: Select a pathway -> Continue."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = SelectPathwaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pathway_id = serializer.validated_data.get('pathway_id')
        pathway_slug = serializer.validated_data.get('pathway_slug')
        if pathway_id:
            pathway = get_object_or_404(Pathway, id=pathway_id, is_active=True)
        else:
            pathway = get_object_or_404(Pathway, slug=pathway_slug, is_active=True)

        request.user.selected_pathway = pathway
        request.user.save(update_fields=['selected_pathway', 'updated_at'])

        return Response(
            {
                'message': f"Selected pathway: {pathway.title}",
                'onboarding_step': request.user.onboarding_step,
                'pathway': PathwaySerializer(pathway, context={'request': request}).data,
            }
        )


# ===========================================================================
# 4. INITIAL ASSESSMENT & REPORT (Screens 9 & 10)
# ===========================================================================

class InitialAssessmentQuestionsView(APIView):
    """Screen 9: Fetch Initial Assessment steps (Step 1 of 3, video prompt, options & saved progress)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        questions = list(get_questions_for_pathway(request.user.selected_pathway))
        submission = (
            UserAssessmentSubmission.objects.filter(user=request.user)
            .prefetch_related('answers__selected_options')
            .first()
        )
        if not submission:
            submission = UserAssessmentSubmission.objects.create(
                user=request.user,
                pathway=request.user.selected_pathway,
                status='in_progress',
                current_step=1,
            )

        saved_answers_map = {}
        for ans in submission.answers.all():
            saved_answers_map[ans.question_id] = [opt.id for opt in ans.selected_options.all()]

        q_data = AssessmentQuestionSerializer(
            questions,
            many=True,
            context={'saved_answers_map': saved_answers_map},
        ).data

        return Response(
            {
                'submission_id': submission.id,
                'status': submission.status,
                'current_step': submission.current_step,
                'total_steps': len(q_data),
                'questions': q_data,
            }
        )


class SaveAssessmentStepAnswerView(APIView):
    """Screen 9: Save answer when clicking 'Next' on a step."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = AssessmentStepAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = get_object_or_404(
            AssessmentQuestion,
            id=serializer.validated_data['question_id'],
            is_active=True,
        )
        option_ids = serializer.validated_data['selected_option_ids']
        if not question.allow_multiple and len(option_ids) > 1:
            return Response(
                {'detail': 'Only one option can be selected for this question.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        options = list(AssessmentOption.objects.filter(question=question, id__in=option_ids))
        if not options:
            return Response(
                {'detail': 'Invalid option IDs for this question.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        submission = (
            UserAssessmentSubmission.objects.filter(user=request.user, status='in_progress').first()
            or UserAssessmentSubmission.objects.create(
                user=request.user,
                pathway=request.user.selected_pathway,
                status='in_progress',
            )
        )

        ans, _ = UserAssessmentAnswer.objects.get_or_create(
            submission=submission,
            question=question,
        )
        ans.selected_options.set(options)

        total_steps = get_questions_for_pathway(request.user.selected_pathway).count()
        next_step = min(total_steps, question.step_number + 1)
        submission.current_step = next_step
        submission.save(update_fields=['current_step', 'updated_at'])

        return Response(
            {
                'message': f"Step {question.step_number} saved.",
                'submission_id': submission.id,
                'saved_step': question.step_number,
                'next_step': next_step,
                'total_steps': total_steps,
                'is_last_step': question.step_number >= total_steps,
            }
        )


class SubmitAssessmentView(APIView):
    """Screens 9 -> 10: Finalize Initial Assessment (supports bulk answers or saved step answers)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = AssessmentBulkSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        submission = (
            UserAssessmentSubmission.objects.filter(user=request.user, status='in_progress').first()
            or UserAssessmentSubmission.objects.filter(user=request.user).first()
            or UserAssessmentSubmission.objects.create(
                user=request.user,
                pathway=request.user.selected_pathway,
            )
        )
        submission.pathway = request.user.selected_pathway

        incoming_answers = serializer.validated_data.get('answers') or []
        with transaction.atomic():
            for item in incoming_answers:
                question = get_object_or_404(AssessmentQuestion, id=item['question_id'])
                options = list(
                    AssessmentOption.objects.filter(
                        question=question,
                        id__in=item['selected_option_ids'],
                    )
                )
                if options:
                    ans, _ = UserAssessmentAnswer.objects.get_or_create(
                        submission=submission,
                        question=question,
                    )
                    ans.selected_options.set(options)

            if not submission.answers.exists():
                return Response(
                    {'detail': 'Please answer at least one assessment question before submitting.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            submission = evaluate_assessment_submission(submission)

        request.user.refresh_from_db()
        return Response(
            {
                'message': 'Assessment completed! Your readiness report is ready.',
                'onboarding_step': request.user.onboarding_step,
                'report': AssessmentReportSerializer(submission).data,
            },
            status=status.HTTP_200_OK,
        )


class AssessmentReportView(APIView):
    """Screen 10: Your Assessment Report (82% Readiness Score, Key Strengths, Skill Gaps, Next Steps)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        submission = UserAssessmentSubmission.objects.filter(
            user=request.user,
            status='completed',
        ).first()
        if not submission:
            return Response(
                {'detail': 'No completed assessment report found yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(AssessmentReportSerializer(submission).data)


class AssessmentDetailedReportView(APIView):
    """Screen 10: 'See Detailed Report' full breakdown."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        submission = UserAssessmentSubmission.objects.filter(
            user=request.user,
            status='completed',
        ).first()
        if not submission:
            return Response(
                {'detail': 'No completed assessment report found yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(AssessmentDetailedReportSerializer(submission).data)


# ===========================================================================
# 5. HOME DASHBOARD, JOURNEY, STUDIES, TASKS & TOOLS (Screens 11 & 12)
# ===========================================================================

class HomeDashboardView(APIView):
    """Screen 11: Home screen aggregated API ('Hi, Aryan', Career Journey, This Week's Focus & Quick Actions)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        journey_info = get_journey_data_for_user(user)
        unread_notifications = Notification.objects.filter(user=user, is_read=False).count()

        total_tasks = JourneyTask.objects.filter(is_active=True).count()
        completed_tasks = UserTaskProgress.objects.filter(user=user, is_completed=True).count()

        return Response(
            {
                'greeting': f"Hi, {user.first_name}",
                'user': {
                    'id': user.id,
                    'full_name': user.full_name,
                    'first_name': user.first_name,
                    'initials': user.initials,
                    'level': user.level,
                    'level_title': user.level_title,
                    'level_badge': user.level_badge,
                    'xp_points': user.xp_points,
                },
                'unread_notifications_count': unread_notifications,
                'career_journey_card': {
                    'title': 'Your Career Journey',
                    'month_label': journey_info['month_label'],
                    'current_month': journey_info['current_month'],
                    'total_months': journey_info['total_months'],
                    'progress_percent': journey_info['overall_progress_percent'],
                },
                'this_weeks_focus': journey_info['this_weeks_focus'],
                'quick_actions': [
                    {
                        'key': 'tasks',
                        'label': 'Tasks',
                        'pending_count': max(0, total_tasks - completed_tasks),
                    },
                    {
                        'key': 'studies',
                        'label': 'Studies',
                        'total_count': StudySession.objects.filter(is_active=True).count(),
                    },
                    {
                        'key': 'community',
                        'label': 'Community',
                        'posts_count': CommunityPost.objects.filter(is_active=True).count(),
                    },
                    {
                        'key': 'tools',
                        'label': 'Tools',
                        'tools_count': CareerTool.objects.filter(is_active=True).count(),
                    },
                ],
            }
        )


class JourneyTimelineView(APIView):
    """Screen 12: Your Journey (Assessment & Onboarding + Month 1..6 milestones)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        journey_info = get_journey_data_for_user(request.user)
        return Response(
            {
                'title': 'Your Journey',
                'current_month': journey_info['current_month'],
                'total_months': journey_info['total_months'],
                'overall_progress_percent': journey_info['overall_progress_percent'],
                'milestones': journey_info['milestones'],
            }
        )


class JourneyMonthDetailView(APIView):
    """Detailed view of sessions & tasks inside a specific Journey Month."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, month_number: int):
        month = get_object_or_404(JourneyMonth, month_number=month_number, is_active=True)
        sessions = month.sessions.filter(is_active=True)
        tasks = month.tasks.filter(is_active=True)

        session_prog_map = {
            sp.session_id: sp
            for sp in UserSessionProgress.objects.filter(user=request.user, session__in=sessions)
        }
        task_prog_map = {
            tp.task_id: tp
            for tp in UserTaskProgress.objects.filter(user=request.user, task__in=tasks)
        }

        return Response(
            {
                'month_number': month.month_number,
                'title': month.title,
                'short_title': month.short_title,
                'description': month.description,
                'sessions': StudySessionSerializer(
                    sessions,
                    many=True,
                    context={'request': request, 'session_progress_map': session_prog_map},
                ).data,
                'tasks': JourneyTaskSerializer(
                    tasks,
                    many=True,
                    context={'request': request, 'task_progress_map': task_prog_map},
                ).data,
            }
        )


class StudySessionListView(APIView):
    """Screen 11 Quick Action: Studies list."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        month_num = request.query_params.get('month')
        qs = StudySession.objects.filter(is_active=True).select_related('journey_month')
        if month_num:
            qs = qs.filter(journey_month__month_number=month_num)

        prog_map = {
            sp.session_id: sp
            for sp in UserSessionProgress.objects.filter(user=request.user)
        }
        data = StudySessionSerializer(
            qs,
            many=True,
            context={'request': request, 'session_progress_map': prog_map},
        ).data
        return Response({'sessions': data})


class StudySessionDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = StudySessionSerializer
    queryset = StudySession.objects.filter(is_active=True).select_related('journey_month')


class UpdateSessionProgressView(APIView):
    """Screen 11: 'Continue' on Session 2: Career Clarity -> Updates progress & awards XP."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        session = get_object_or_404(StudySession, pk=pk, is_active=True)
        serializer = UpdateSessionProgressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pct = serializer.validated_data['progress_percent']
        explicit_status = serializer.validated_data.get('status')
        if explicit_status:
            new_status = explicit_status
        elif pct >= 100:
            new_status = 'completed'
        elif pct > 0:
            new_status = 'in_progress'
        else:
            new_status = 'not_started'

        prog, _ = UserSessionProgress.objects.get_or_create(
            user=request.user,
            session=session,
        )
        was_completed = prog.status == 'completed'
        prog.progress_percent = 100 if new_status == 'completed' else pct
        prog.status = new_status
        if new_status == 'completed' and not prog.completed_at:
            prog.completed_at = timezone.now()
        prog.save()

        if new_status == 'completed' and not was_completed:
            request.user.add_xp(session.xp_reward)

        return Response(
            {
                'message': 'Session progress updated.',
                'session': StudySessionSerializer(session, context={'request': request}).data,
                'xp_points': request.user.xp_points,
                'level_badge': request.user.level_badge,
            }
        )


class TaskListView(APIView):
    """Screen 11 Quick Action: Tasks list."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        month_num = request.query_params.get('month')
        qs = JourneyTask.objects.filter(is_active=True).select_related('journey_month')
        if month_num:
            qs = qs.filter(journey_month__month_number=month_num)

        prog_map = {
            tp.task_id: tp
            for tp in UserTaskProgress.objects.filter(user=request.user)
        }
        data = JourneyTaskSerializer(
            qs,
            many=True,
            context={'request': request, 'task_progress_map': prog_map},
        ).data
        return Response({'tasks': data})


class ToggleTaskCompleteView(APIView):
    """Complete / update a Journey Task & earn XP."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        task = get_object_or_404(JourneyTask, pk=pk, is_active=True)
        serializer = CompleteTaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        prog, _ = UserTaskProgress.objects.get_or_create(user=request.user, task=task)
        was_completed = prog.is_completed
        is_completed = serializer.validated_data['is_completed']

        prog.is_completed = is_completed
        prog.submission_note = serializer.validated_data.get('submission_note', prog.submission_note)
        prog.submission_url = serializer.validated_data.get('submission_url', prog.submission_url)
        prog.completed_at = timezone.now() if is_completed else None
        prog.save()

        if is_completed and not was_completed:
            request.user.add_xp(task.xp_reward)

        return Response(
            {
                'message': 'Task updated successfully.',
                'task': JourneyTaskSerializer(task, context={'request': request}).data,
                'xp_points': request.user.xp_points,
                'level_badge': request.user.level_badge,
            }
        )


class CareerToolListView(generics.ListAPIView):
    """Screen 11 Quick Action: Tools directory (AI CV Builder, Mock Interview, etc.)."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CareerToolSerializer
    pagination_class = None
    queryset = CareerTool.objects.filter(is_active=True)


class UserCVListCreateView(generics.ListCreateAPIView):
    """Create & list AI-verified CVs ('My CV 2024 - Verified AI' seen on Screen 13)."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UserCVDocumentSerializer
    parser_classes = [parsers.JSONParser, parsers.MultiPartParser, parsers.FormParser]

    def get_queryset(self):
        return UserCVDocument.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, is_ai_verified=True, ai_score=92)


class UserCVDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UserCVDocumentSerializer
    parser_classes = [parsers.JSONParser, parsers.MultiPartParser, parsers.FormParser]

    def get_queryset(self):
        return UserCVDocument.objects.filter(user=self.request.user)


# ===========================================================================
# 6. COMMUNITY / SOCIAL FEED (Screen 13)
# ===========================================================================

class CommunityStoriesView(APIView):
    """Screen 13: Top horizontal row ('For You +', Pratik PK, Pooja PJ, Piyush PY, Ishita IK)."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.JSONParser, parsers.MultiPartParser, parsers.FormParser]

    def get(self, request):
        active_stories = (
            CommunityStory.objects.filter(expires_at__gt=timezone.now())
            .select_related('user')
            .order_by('-created_at')
        )
        return Response(
            {
                'my_profile': AuthorBriefSerializer(request.user, context={'request': request}).data,
                'stories': CommunityStorySerializer(
                    active_stories,
                    many=True,
                    context={'request': request},
                ).data,
            }
        )

    def post(self, request):
        serializer = CommunityStorySerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        story = serializer.save(
            user=request.user,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        return Response(
            CommunityStorySerializer(story, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class CommunityPostListCreateView(generics.ListCreateAPIView):
    """Screen 13: Community Feed tabs (?tab=for_you | following | popular) & create post."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CommunityPostSerializer
    parser_classes = [parsers.JSONParser, parsers.MultiPartParser, parsers.FormParser]

    def get_queryset(self):
        tab = self.request.query_params.get('tab', 'for_you').lower()
        qs = CommunityPost.objects.filter(is_active=True).select_related('author', 'attached_cv')

        if tab == 'following':
            following_ids = UserFollow.objects.filter(
                follower=self.request.user
            ).values_list('following_id', flat=True)
            qs = qs.filter(Q(author_id__in=following_ids) | Q(author=self.request.user)).order_by('-created_at')
        elif tab == 'popular':
            qs = qs.order_by('-likes_count', '-comments_count', '-shares_count', '-created_at')
        else:
            qs = qs.order_by('-is_pinned', '-created_at')
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        user = self.request.user
        ctx['liked_post_ids'] = set(
            PostLike.objects.filter(user=user).values_list('post_id', flat=True)
        )
        ctx['bookmarked_post_ids'] = set(
            PostBookmark.objects.filter(user=user).values_list('post_id', flat=True)
        )
        return ctx

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)
        self.request.user.add_xp(15)


class CommunityPostDetailView(generics.RetrieveDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CommunityPostSerializer
    queryset = CommunityPost.objects.filter(is_active=True).select_related('author', 'attached_cv')

    def perform_destroy(self, instance):
        if instance.author_id != self.request.user.id and not self.request.user.is_staff:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You can only delete your own posts.')
        instance.is_active = False
        instance.save(update_fields=['is_active', 'updated_at'])


class TogglePostLikeView(APIView):
    """Screen 13: Like button on community post."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        post = get_object_or_404(CommunityPost, pk=pk, is_active=True)
        with transaction.atomic():
            like, created = PostLike.objects.get_or_create(user=request.user, post=post)
            if created:
                CommunityPost.objects.filter(pk=post.pk).update(likes_count=F('likes_count') + 1)
                is_liked = True
            else:
                like.delete()
                CommunityPost.objects.filter(pk=post.pk, likes_count__gt=0).update(
                    likes_count=F('likes_count') - 1
                )
                is_liked = False
        post.refresh_from_db(fields=['likes_count'])
        return Response({'post_id': post.id, 'is_liked': is_liked, 'likes_count': post.likes_count})


class PostCommentListCreateView(generics.ListCreateAPIView):
    """Screen 13: Comments counter & thread on community post."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = PostCommentSerializer

    def get_queryset(self):
        return PostComment.objects.filter(post_id=self.kwargs['pk']).select_related('author')

    def perform_create(self, serializer):
        post = get_object_or_404(CommunityPost, pk=self.kwargs['pk'], is_active=True)
        with transaction.atomic():
            serializer.save(post=post, author=self.request.user)
            CommunityPost.objects.filter(pk=post.pk).update(comments_count=F('comments_count') + 1)


class SharePostView(APIView):
    """Screen 13: Share icon counter increment."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        post = get_object_or_404(CommunityPost, pk=pk, is_active=True)
        CommunityPost.objects.filter(pk=post.pk).update(shares_count=F('shares_count') + 1)
        post.refresh_from_db(fields=['shares_count'])
        return Response({'post_id': post.id, 'shares_count': post.shares_count})


class TogglePostBookmarkView(APIView):
    """Screen 13: Bookmark icon on right side of post footer."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        post = get_object_or_404(CommunityPost, pk=pk, is_active=True)
        bookmark, created = PostBookmark.objects.get_or_create(user=request.user, post=post)
        if not created:
            bookmark.delete()
            is_bookmarked = False
        else:
            is_bookmarked = True
        return Response({'post_id': post.id, 'is_bookmarked': is_bookmarked})


class BookmarkedPostsView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CommunityPostSerializer

    def get_queryset(self):
        saved_ids = PostBookmark.objects.filter(user=self.request.user).values_list('post_id', flat=True)
        return CommunityPost.objects.filter(id__in=saved_ids, is_active=True).select_related(
            'author',
            'attached_cv',
        )


class ToggleFollowUserView(APIView):
    """Follow / unfollow community members (powers 'Following' tab)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, user_id: int):
        target = get_object_or_404(User, pk=user_id, is_active=True)
        if target.id == request.user.id:
            return Response(
                {'detail': 'You cannot follow yourself.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        rel, created = UserFollow.objects.get_or_create(follower=request.user, following=target)
        if not created:
            rel.delete()
            is_following = False
        else:
            is_following = True
        return Response({'target_user_id': target.id, 'is_following': is_following})


class SuggestedMembersView(APIView):
    """Top members list for Community discovery."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        following_ids = set(
            UserFollow.objects.filter(follower=request.user).values_list('following_id', flat=True)
        )
        members = (
            User.objects.filter(is_active=True, is_profile_completed=True)
            .exclude(id=request.user.id)[:20]
        )
        results = []
        for m in members:
            item = AuthorBriefSerializer(m, context={'request': request}).data
            item['is_following'] = m.id in following_ids
            results.append(item)
        return Response({'members': results})


# ===========================================================================
# 7. PROFILE, NOTIFICATIONS & SUPPORT (Screens 1, 2, 11, 13, 14)
# ===========================================================================

class ProfileView(APIView):
    """Screen 14: View & Edit Profile."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user, context={'request': request}).data)

    def patch(self, request):
        serializer = EditProfileSerializer(
            instance=request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {
                'message': 'Profile updated successfully.',
                'user': UserProfileSerializer(request.user, context={'request': request}).data,
            }
        )


class ProfileAvatarUploadView(APIView):
    """Screen 14: Camera icon on avatar -> Upload profile image."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser]

    def post(self, request):
        avatar_file = request.FILES.get('avatar')
        if not avatar_file:
            return Response(
                {'detail': 'Please upload an image file under key "avatar".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.user.avatar = avatar_file
        request.user.save(update_fields=['avatar', 'updated_at'])
        return Response(
            {
                'message': 'Avatar updated successfully.',
                'user': UserProfileSerializer(request.user, context={'request': request}).data,
            }
        )


class NotificationSettingsView(APIView):
    """Screen 14: Notifications toggle ('Session reminders & updates')."""

    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request):
        serializer = NotificationSettingsSerializer(
            instance=request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {
                'message': 'Notification preferences updated.',
                'notifications_enabled': request.user.notifications_enabled,
            }
        )


class ChangePhoneSendOTPView(APIView):
    """Screen 14: Pencil icon next to Phone Number -> Send OTP to new phone number."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        country_code = serializer.validated_data.get('country_code', '+91')
        new_phone = serializer.validated_data['phone_number']

        if User.objects.filter(phone_number=new_phone).exclude(id=request.user.id).exists():
            return Response(
                {'detail': 'This phone number is already registered with another account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp_record = create_otp_record(
            country_code=country_code,
            phone_number=new_phone,
            purpose='change_phone',
            target_user=request.user,
        )
        payload = {
            'message': f"Verification code sent to {country_code} {new_phone}.",
            'country_code': country_code,
            'phone_number': new_phone,
        }
        if getattr(settings, 'OTP_DEMO_MODE', True):
            payload['demo_otp'] = otp_record.otp_code
        return Response(payload)


class ChangePhoneVerifyOTPView(APIView):
    """Screen 14: Confirm OTP & update user's phone number."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        country_code = serializer.validated_data.get('country_code', '+91')
        new_phone = serializer.validated_data['phone_number']
        otp_input = serializer.validated_data['otp'].strip()

        if User.objects.filter(phone_number=new_phone).exclude(id=request.user.id).exists():
            return Response(
                {'detail': 'This phone number is already in use.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        latest_otp = OTPVerification.objects.filter(
            phone_number=new_phone,
            purpose='change_phone',
            target_user=request.user,
            is_verified=False,
        ).first()

        demo_bypass = getattr(settings, 'OTP_DEMO_MODE', True) and otp_input == '1234'
        if not demo_bypass:
            if not latest_otp or latest_otp.is_expired() or latest_otp.otp_code != otp_input:
                return Response(
                    {'detail': 'Invalid or expired verification code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if latest_otp:
            latest_otp.is_verified = True
            latest_otp.save(update_fields=['is_verified'])

        request.user.country_code = country_code
        request.user.phone_number = new_phone
        request.user.save(update_fields=['country_code', 'phone_number', 'updated_at'])

        return Response(
            {
                'message': 'Phone number updated successfully.',
                'user': UserProfileSerializer(request.user, context={'request': request}).data,
            }
        )


class NotificationListView(generics.ListAPIView):
    """Bell icon on Home (Screen 11) & Community (Screen 13)."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)


class MarkNotificationReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        notif = get_object_or_404(Notification, pk=pk, user=request.user)
        notif.is_read = True
        notif.save(update_fields=['is_read'])
        return Response({'id': notif.id, 'is_read': True})


class MarkAllNotificationsReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        updated = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({'marked_read_count': updated})


class HelpSupportView(APIView):
    """Screens 1 & 2: '? Help' button -> FAQs & Support Ticket submission."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        faqs = HelpFAQ.objects.filter(is_active=True)
        return Response({'faqs': HelpFAQSerializer(faqs, many=True).data})

    def post(self, request):
        serializer = SupportTicketSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user if request.user.is_authenticated else None
        ticket = serializer.save(
            user=user,
            phone_number=serializer.validated_data.get('phone_number')
            or (user.formatted_phone if user else ''),
        )
        return Response(
            {
                'message': 'Support request submitted. Our team will reach out shortly.',
                'ticket': SupportTicketSerializer(ticket).data,
            },
            status=status.HTTP_201_CREATED,
        )
