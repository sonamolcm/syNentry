import os
import sys
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from app.models import (
    AdminRole,
    AssessmentOption,
    AssessmentQuestion,
    CareerTool,
    CommunityPost,
    CommunityStory,
    HelpFAQ,
    JourneyMonth,
    JourneyTask,
    MembershipPlan,
    Pathway,
    StudySession,
    User,
    UserCVDocument,
)


class Command(BaseCommand):
    help = 'Seeds initial Synentry app data matching all mobile app screens.'

    def handle(self, *args, **options):
        # 1. Membership Plan (Screens 4 & 5: ₹340)
        MembershipPlan.objects.update_or_create(
            slug='synentry-career-pass',
            defaults={
                'name': 'Become a Member',
                'subtitle': 'Unlock membership benefits by completing your registration.',
                'fee_inr': Decimal('340.00'),
                'currency': 'INR',
                'is_active': True,
                'benefits': [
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
            },
        )

        # 2. Pathways (Screen 8: Choose Your Pathway)
        pathways_data = [
            {
                'slug': 'career-and-employment',
                'title': 'Career & Employment',
                'subtitle': 'Build industry-ready skills.',
                'icon': 'briefcase',
                'accent_color': '#7C3AED',
                'order': 1,
            },
            {
                'slug': 'business-and-entrepreneurship',
                'title': 'Business & Entrepreneurship',
                'subtitle': 'Start and grow your own venture.',
                'icon': 'rocket',
                'accent_color': '#F59E0B',
                'order': 2,
            },
            {
                'slug': 'social-entrepreneurship',
                'title': 'Social Entrepreneurship',
                'subtitle': 'Create impact through people.',
                'icon': 'leaf',
                'accent_color': '#10B981',
                'order': 3,
            },
            {
                'slug': 'freelancing-and-independent-work',
                'title': 'Freelancing & Independent Work',
                'subtitle': 'Gain real-world experience.',
                'icon': 'laptop',
                'accent_color': '#0EA5E9',
                'order': 4,
            },
        ]
        for p in pathways_data:
            Pathway.objects.update_or_create(slug=p['slug'], defaults=p)

        # 3. Initial Assessment (Screen 9: Step 1 of 3)
        questions_data = [
            {
                'step_number': 1,
                'question_text': 'Which situations best describes your approach to a new challenge?',
                'video_url': 'https://cdn.synentry.example/videos/assessment-step-1.mp4',
                'allow_multiple': True,
                'options': [
                    ('I seek a new project or topic', 25, 'Initiative', 'Structured Planning', 'Projects'),
                    ('I enjoy guidance and clear steps', 22, 'Structured Execution', 'Advanced Tools', 'Mentors'),
                    ('I try different solutions quickly', 28, 'Problem Solving', 'Industry Exposure', 'Practice'),
                    ('I prefer to watch how others do it', 20, 'Observation & Learning', 'Hands-on Practice', 'Projects'),
                ],
            },
            {
                'step_number': 2,
                'question_text': 'How do you usually collaborate when working on team goals?',
                'video_url': 'https://cdn.synentry.example/videos/assessment-step-2.mp4',
                'allow_multiple': True,
                'options': [
                    ('I coordinate tasks and communicate updates clearly', 28, 'Communication', 'Technical Depth', 'Mentors'),
                    ('I focus deeply on solving the hardest technical part', 26, 'Problem Solving', 'Networking', 'Projects'),
                    ('I brainstorm creative ideas and prototypes', 25, 'Creativity', 'Advanced Tools', 'Practice'),
                    ('I review quality and support teammates', 23, 'Teamwork', 'Industry Exposure', 'Mentors'),
                ],
            },
            {
                'step_number': 3,
                'question_text': 'What is your primary goal for the next 6 months?',
                'video_url': 'https://cdn.synentry.example/videos/assessment-step-3.mp4',
                'allow_multiple': True,
                'options': [
                    ('Build a strong portfolio of real-world projects', 28, 'Goal Clarity', 'Industry Exposure', 'Projects'),
                    ('Master industry tools and interview readiness', 27, 'Problem Solving', 'Advanced Tools', 'Practice'),
                    ('Connect with mentors and industry peers', 25, 'Communication', 'Industry Exposure', 'Mentors'),
                    ('Launch an independent product or freelance service', 26, 'Entrepreneurial Drive', 'Advanced Tools', 'Projects'),
                ],
            },
        ]

        for qd in questions_data:
            q_obj, _ = AssessmentQuestion.objects.update_or_create(
                pathway=None,
                step_number=qd['step_number'],
                defaults={
                    'question_text': qd['question_text'],
                    'video_url': qd['video_url'],
                    'allow_multiple': qd['allow_multiple'],
                    'is_active': True,
                },
            )
            for idx, (opt_text, weight, strength, gap, step_rec) in enumerate(qd['options'], start=1):
                AssessmentOption.objects.update_or_create(
                    question=q_obj,
                    order=idx,
                    defaults={
                        'option_text': opt_text,
                        'score_weight': weight,
                        'strength_tag': strength,
                        'skill_gap_tag': gap,
                        'recommended_step_tag': step_rec,
                    },
                )

        # 4. 6-Month Journey Milestones (Screens 11 & 12)
        months_data = [
            (1, 'Month 1: Self & Career Clarity', 'Self & Career Clarity', 0),
            (2, 'Month 2: Skills & Readiness', 'Skills & Readiness', 19),
            (3, 'Month 3: Project Experience', 'Project Experience', 39),
            (4, 'Month 4: Industry & Exposure', 'Industry & Exposure', 49),
            (5, 'Month 5: Growth & Results', 'Growth & Results', 69),
            (6, 'Month 6: Outcome & Next Steps', 'Outcome & Next Steps', 149),
        ]
        month_objs = {}
        for m_num, title, short_title, offset in months_data:
            m_obj, _ = JourneyMonth.objects.update_or_create(
                pathway=None,
                month_number=m_num,
                defaults={
                    'title': title,
                    'short_title': short_title,
                    'description': f"Structured sessions and practical tasks for {short_title}.",
                    'unlock_offset_days': offset,
                    'is_active': True,
                },
            )
            month_objs[m_num] = m_obj

        # 5. Study Sessions & Tasks (Screen 11: Session 2: Career Clarity)
        m1 = month_objs[1]
        s1, _ = StudySession.objects.update_or_create(
            journey_month=m1,
            session_number=1,
            defaults={
                'title': 'Session 1: Discovering Your Strengths',
                'description': 'Map your core strengths, values, and working style.',
                'duration_minutes': 20,
                'xp_reward': 50,
                'is_weekly_focus': False,
            },
        )
        s2, _ = StudySession.objects.update_or_create(
            journey_month=m1,
            session_number=2,
            defaults={
                'title': 'Session 2: Career Clarity',
                'description': 'Understand your interests and explore possible paths.',
                'duration_minutes': 25,
                'xp_reward': 50,
                'is_weekly_focus': True,
            },
        )
        StudySession.objects.update_or_create(
            journey_month=m1,
            session_number=3,
            defaults={
                'title': 'Session 3: Building Your 6-Month Action Plan',
                'description': 'Set measurable weekly milestones tailored to your chosen pathway.',
                'duration_minutes': 30,
                'xp_reward': 60,
                'is_weekly_focus': False,
            },
        )

        JourneyTask.objects.update_or_create(
            journey_month=m1,
            order=1,
            defaults={
                'session': s1,
                'title': 'Complete Your Personal Strengths Worksheet',
                'description': 'List 3 key strengths and 2 real examples where you applied them.',
                'xp_reward': 25,
            },
        )
        JourneyTask.objects.update_or_create(
            journey_month=m1,
            order=2,
            defaults={
                'session': s2,
                'title': 'Generate Your First AI-Verified CV',
                'description': 'Use Synentry AI CV Builder to draft your industry-ready resume.',
                'xp_reward': 40,
            },
        )

        # 6. Career Tools (Screen 11: Tools & Screen 13: AI CV tool)
        tools_data = [
            ('ai-cv-builder', 'AI CV Builder', 'Structure your resume with AI-verified industry keywords.', 'file-text', True, 1),
            ('mock-interview', 'AI Mock Interview', 'Practice role-specific interviews with instant feedback.', 'mic', True, 2),
            ('skill-gap-tracker', 'Skill Gap Tracker', 'Track competencies required for your target roles.', 'bar-chart', True, 3),
            ('portfolio-showcase', 'Portfolio Builder', 'Publish your projects and share with mentors.', 'layout', False, 4),
        ]
        for slug, name, desc, icon, is_ai, order in tools_data:
            CareerTool.objects.update_or_create(
                slug=slug,
                defaults={
                    'name': name,
                    'description': desc,
                    'icon': icon,
                    'is_ai_powered': is_ai,
                    'order': order,
                },
            )

        # 7. Sample Community Members, Stories & Posts (Screen 13)
        story_members = [
            ('9000000001', 'Pratik Kumar', '#FEF3C7'),
            ('9000000002', 'Pooja Joshi', '#FCE7F3'),
            ('9000000003', 'Piyush Yadav', '#CCFBF1'),
            ('9000000004', 'Ishita Kapoor', '#E0E7FF'),
        ]
        for phone, full_name, ring_color in story_members:
            member, _ = User.objects.get_or_create(
                phone_number=phone,
                defaults={
                    'full_name': full_name,
                    'is_phone_verified': True,
                    'is_profile_completed': True,
                    'is_member': True,
                    'avatar_bg_color': ring_color,
                },
            )
            if not member.stories.filter(expires_at__gt=timezone.now()).exists():
                CommunityStory.objects.create(
                    user=member,
                    caption=f"{full_name.split()[0]}'s weekly progress update!",
                    ring_bg_color=ring_color,
                    expires_at=timezone.now() + timedelta(days=7),
                )

        rohit, _ = User.objects.get_or_create(
            phone_number='9000000005',
            defaults={
                'full_name': 'Rohit Nair',
                'is_phone_verified': True,
                'is_profile_completed': True,
                'is_member': True,
                'avatar_bg_color': '#7C3AED',
            },
        )
        rohit_cv, _ = UserCVDocument.objects.get_or_create(
            user=rohit,
            title='My CV 2024',
            defaults={
                'headline': 'Aspiring Software Engineer',
                'summary': 'Structured using Synentry AI CV Builder with industry keywords.',
                'skills': ['Python', 'Django', 'Problem Solving', 'Communication'],
                'is_ai_verified': True,
                'ai_score': 94,
            },
        )
        CommunityPost.objects.get_or_create(
            author=rohit,
            content=(
                "Completed my first CV today! Synentry's AI tool really helped me "
                "with structure and industry keywords. 🌟"
            ),
            defaults={
                'attached_cv': rohit_cv,
                'likes_count': 42,
                'comments_count': 8,
                'shares_count': 3,
            },
        )

        ananya, _ = User.objects.get_or_create(
            phone_number='9000000006',
            defaults={
                'full_name': 'Ananya Roy',
                'is_phone_verified': True,
                'is_profile_completed': True,
                'is_member': True,
                'avatar_bg_color': '#FCE7F3',
            },
        )
        CommunityPost.objects.get_or_create(
            author=ananya,
            content='Just wrapped up Session 2: Career Clarity! Super excited for Month 1 tasks.',
            defaults={
                'likes_count': 27,
                'comments_count': 5,
                'shares_count': 1,
            },
        )

        # 8. Help FAQs (Screens 1 & 2 '? Help')
        faqs = [
            (
                'How do I receive my 4-digit verification code?',
                'Enter your 10-digit mobile number and tap Get Verification Code. You will receive a 4-digit OTP within seconds.',
                1,
            ),
            (
                'What is included in the ₹340 Synentry Membership fee?',
                'Your one-time ₹340 fee activates your Career Pass, unlocks the 6-month guided career journey, AI career tools, community access, and member support.',
                2,
            ),
            (
                'Which payment methods are supported?',
                'We process payments securely via Razorpay supporting UPI (GPay, PhonePe, Paytm, UPI ID), Debit/Credit Cards, and Net Banking.',
                3,
            ),
        ]
        for q, a, order in faqs:
            HelpFAQ.objects.update_or_create(
                question=q,
                defaults={'answer': a, 'category': 'Onboarding', 'order': order, 'is_active': True},
            )

        # 9. Default Admin Panel Superuser (never modifies an existing Super Admin)
        existing_su = User.objects.filter(is_superuser=True).first()
        if not existing_su:
            init_password = os.getenv('SUPERADMIN_INITIAL_PASSWORD', '').strip()
            if not init_password:
                if 'test' in sys.argv:
                    init_password = 'admin@555'
                else:
                    raise CommandError(
                        'SUPERADMIN_INITIAL_PASSWORD environment variable is required to create a new Super Admin.'
                    )
            User.objects.create_superuser(
                phone_number='9999999999',
                username='synentry_admin',
                full_name='Synentry Admin',
                password=init_password,
            )

        # 10. Default Configurable RBAC Admin Roles (Legacy + 6 Department Admin + Staff presets)
        legacy_roles = [
            {
                'slug': 'finance-admin',
                'name': 'Finance Admin',
                'department': 'finance',
                'role_type': 'department_admin',
                'description': 'View membership payments and export payment logs.',
                'permissions': ['overview.view', 'payments.view', 'payments.export'],
            },
            {
                'slug': 'curriculum-manager',
                'name': 'Academic & Curriculum Admin',
                'department': 'academic',
                'role_type': 'department_admin',
                'description': 'Manage pathways, assessment questions, 6-month journey, and export assessment reports.',
                'permissions': [
                    'overview.view',
                    'assessments.view',
                    'assessments.manage',
                    'assessments.export',
                    'journey.view',
                    'journey.manage',
                ],
            },
            {
                'slug': 'community-moderator',
                'name': 'Community & Support Admin',
                'department': 'community',
                'role_type': 'department_admin',
                'description': 'View users, moderate community posts, and resolve support tickets.',
                'permissions': [
                    'overview.view',
                    'users.view',
                    'community.view',
                    'community.moderate',
                    'support.view',
                    'support.manage',
                ],
            },
            {
                'slug': 'operations-analyst',
                'name': 'Operations & Audit Analyst',
                'department': 'leadership',
                'role_type': 'department_admin',
                'description': 'Read-only access across modules, CSV exports, and Audit Logs.',
                'permissions': [
                    'overview.view',
                    'users.view',
                    'users.export',
                    'payments.view',
                    'payments.export',
                    'assessments.view',
                    'assessments.export',
                    'journey.view',
                    'community.view',
                    'support.view',
                    'audit.view',
                ],
            },
        ]
        for role_def in legacy_roles:
            role_obj, created = AdminRole.objects.get_or_create(
                slug=role_def['slug'],
                defaults={
                    'name': role_def['name'],
                    'department': role_def['department'],
                    'role_type': role_def['role_type'],
                    'description': role_def['description'],
                    'permissions': role_def['permissions'],
                    'is_active': True,
                },
            )
            if not created and not role_obj.department:
                role_obj.department = role_def['department']
                role_obj.role_type = role_def['role_type']
                role_obj.save(update_fields=['department', 'role_type', 'updated_at'])

        new_department_roles = [
            {
                'slug': 'growth-admin',
                'name': 'Growth Admin',
                'department': 'growth',
                'role_type': 'department_admin',
                'description': 'Oversee acquisition funnel, pending leads, and user CSV exports.',
                'permissions': ['overview.view', 'users.view', 'users.create', 'users.edit', 'users.export'],
            },
            {
                'slug': 'admissions-admin',
                'name': 'Admissions Admin',
                'department': 'admissions',
                'role_type': 'department_admin',
                'description': 'Review eligible members, readiness reports, and export cohorts.',
                'permissions': ['overview.view', 'users.view', 'assessments.view', 'assessments.export', 'users.export'],
            },
            {
                'slug': 'leadership-admin',
                'name': 'Leadership Admin',
                'department': 'leadership',
                'role_type': 'department_admin',
                'description': 'Executive overview, KPIs, revenue, risks, management reports, and audit logs.',
                'permissions': [
                    'overview.view',
                    'users.view',
                    'users.export',
                    'payments.view',
                    'payments.export',
                    'assessments.view',
                    'assessments.export',
                    'journey.view',
                    'community.view',
                    'support.view',
                    'audit.view',
                ],
            },
            {
                'slug': 'growth-staff',
                'name': 'Growth Staff',
                'department': 'growth',
                'role_type': 'department_staff',
                'description': 'View growth funnel and pending leads without deleting records.',
                'permissions': ['overview.view', 'users.view'],
            },
            {
                'slug': 'community-staff',
                'name': 'Community Staff',
                'department': 'community',
                'role_type': 'department_staff',
                'description': 'View members, community posts, and support tickets.',
                'permissions': ['overview.view', 'users.view', 'community.view', 'support.view'],
            },
            {
                'slug': 'finance-staff',
                'name': 'Finance Staff',
                'department': 'finance',
                'role_type': 'department_staff',
                'description': 'View payment ledger and member payments without modifying records.',
                'permissions': ['overview.view', 'payments.view'],
            },
            {
                'slug': 'academic-staff',
                'name': 'Academic Staff',
                'department': 'academic',
                'role_type': 'department_staff',
                'description': 'View curriculum, pathways, and assessment reports.',
                'permissions': ['overview.view', 'pathways.view', 'journey.view', 'assessments.view'],
            },
            {
                'slug': 'admissions-staff',
                'name': 'Admissions Staff',
                'department': 'admissions',
                'role_type': 'department_staff',
                'description': 'View eligible members and readiness scores.',
                'permissions': ['overview.view', 'assessments.view'],
            },
            {
                'slug': 'leadership-staff',
                'name': 'Leadership Staff',
                'department': 'leadership',
                'role_type': 'department_staff',
                'description': 'Read-only access to leadership KPIs and risk summaries.',
                'permissions': ['overview.view'],
            },
        ]
        for role_def in new_department_roles:
            AdminRole.objects.get_or_create(
                slug=role_def['slug'],
                defaults={
                    'name': role_def['name'],
                    'department': role_def['department'],
                    'role_type': role_def['role_type'],
                    'description': role_def['description'],
                    'permissions': role_def['permissions'],
                    'is_active': True,
                },
            )

        self.stdout.write(self.style.SUCCESS('Synentry seed data loaded successfully!'))

