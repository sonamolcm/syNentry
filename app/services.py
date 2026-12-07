import random
from collections import Counter
from datetime import timedelta
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import (
    AssessmentQuestion,
    JourneyMonth,
    OTPVerification,
    StudySession,
    UserSessionProgress,
    UserTaskProgress,
)


def clean_phone_number(phone_number: str) -> str:
    return ''.join(ch for ch in str(phone_number or '') if ch.isdigit())


def generate_otp_code() -> str:
    return f"{random.randint(1000, 9999)}"


def create_otp_record(country_code: str, phone_number: str, purpose: str = 'auth', target_user=None):
    cleaned = clean_phone_number(phone_number)
    otp_code = generate_otp_code()
    expires_at = timezone.now() + timedelta(minutes=getattr(settings, 'OTP_EXPIRY_MINUTES', 5))
    record = OTPVerification.objects.create(
        country_code=country_code or '+91',
        phone_number=cleaned,
        otp_code=otp_code,
        purpose=purpose,
        target_user=target_user,
        expires_at=expires_at,
    )
    return record


def humanize_time_ago(dt) -> str:
    if not dt:
        return ''
    delta = timezone.now() - dt
    seconds = int(max(0, delta.total_seconds()))
    if seconds < 60:
        return 'Just now'
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''} ago"
    months = days // 30
    return f"{months} month{'s' if months != 1 else ''} ago"


def get_questions_for_pathway(pathway=None):
    qs = AssessmentQuestion.objects.filter(is_active=True).prefetch_related('options')
    if pathway:
        pathway_specific = qs.filter(pathway=pathway)
        if pathway_specific.exists():
            return pathway_specific.order_by('step_number', 'id')
    return qs.filter(pathway__isnull=True).order_by('step_number', 'id')


def evaluate_assessment_submission(submission):
    """Calculates Readiness Score, Key Strengths, Skill Gaps & Next Steps (Screen 10)."""
    answers = submission.answers.prefetch_related('selected_options', 'question__options').all()

    earned_points = 0
    max_points = 0
    strength_counter = Counter()
    gap_counter = Counter()
    step_counter = Counter()
    question_feedback = []

    for ans in answers:
        selected = list(ans.selected_options.all())
        all_opts = list(ans.question.options.all())
        if not all_opts:
            continue

        best_opt_score = max(opt.score_weight for opt in all_opts)
        q_max = best_opt_score * (min(2, len(all_opts)) if ans.question.allow_multiple else 1)
        q_earned = sum(opt.score_weight for opt in selected)

        max_points += max(q_max, 1)
        earned_points += min(q_earned, q_max)

        for opt in selected:
            if opt.strength_tag:
                strength_counter[opt.strength_tag] += 1
            if opt.skill_gap_tag:
                gap_counter[opt.skill_gap_tag] += 1
            if opt.recommended_step_tag:
                step_counter[opt.recommended_step_tag] += 1

        question_feedback.append({
            'step_number': ans.question.step_number,
            'question': ans.question.question_text,
            'selected_options': [opt.option_text for opt in selected],
        })

    if max_points > 0:
        raw_ratio = earned_points / max_points
        # Normalize into an encouraging, realistic readiness band (55% - 96%)
        readiness_score = min(96, max(55, round(55 + raw_ratio * 41)))
    else:
        readiness_score = 75

    key_strengths = [item for item, _ in strength_counter.most_common(3)] or [
        'Problem Solving',
        'Communication',
    ]
    skill_gaps = [item for item, _ in gap_counter.most_common(3)] or [
        'Advanced Tools',
        'Industry Exposure',
    ]
    recommended_next_steps = [item for item, _ in step_counter.most_common(3)] or [
        'Practice',
        'Projects',
        'Mentors',
    ]

    submission.readiness_score = readiness_score
    submission.key_strengths = key_strengths
    submission.skill_gaps = skill_gaps
    submission.recommended_next_steps = recommended_next_steps
    submission.detailed_breakdown = {
        'category_scores': {
            'clarity_and_mindset': min(100, readiness_score + 4),
            'problem_solving': readiness_score,
            'execution_readiness': max(45, readiness_score - 6),
            'industry_exposure': max(40, readiness_score - 12),
        },
        'pathway_title': submission.pathway.title if submission.pathway else 'General Career Track',
        'question_responses': question_feedback,
        'summary_note': (
            f"You scored {readiness_score}% on your Initial Career Readiness Assessment. "
            f"Focus on {', '.join(recommended_next_steps)} during Month 1 to bridge your skill gaps."
        ),
    }
    submission.status = 'completed'
    submission.completed_at = timezone.now()
    submission.save()

    user = submission.user
    if not user.is_assessment_completed:
        user.is_assessment_completed = True
        if not user.journey_started_at:
            user.journey_started_at = timezone.now()
        user.save(update_fields=['is_assessment_completed', 'journey_started_at', 'updated_at'])
        user.add_xp(100)

    return submission


def get_journey_data_for_user(user):
    """Builds the 6-month Journey timeline & Home summary (Screens 11 & 12)."""
    months_qs = JourneyMonth.objects.filter(is_active=True)
    if user.selected_pathway_id:
        pathway_months = months_qs.filter(pathway_id=user.selected_pathway_id)
        if pathway_months.exists():
            months_qs = pathway_months
        else:
            months_qs = months_qs.filter(pathway__isnull=True)
    else:
        months_qs = months_qs.filter(pathway__isnull=True)

    months = list(months_qs.prefetch_related('sessions', 'tasks').order_by('month_number'))
    total_months = len(months) or 6

    started_at = user.journey_started_at or user.membership_activated_at or user.created_at
    elapsed_days = max(0, (timezone.now() - started_at).days) if started_at else 0

    session_prog_map = {
        sp.session_id: sp
        for sp in UserSessionProgress.objects.filter(user=user)
    }
    completed_task_ids = set(
        UserTaskProgress.objects.filter(user=user, is_completed=True).values_list('task_id', flat=True)
    )

    milestones = [
        {
            'type': 'onboarding',
            'month_number': 0,
            'title': 'Assessment & Onboarding',
            'status': 'completed' if user.is_assessment_completed else 'in_progress',
            'status_label': 'Completed' if user.is_assessment_completed else 'In Progress',
            'progress_percent': 100 if user.is_assessment_completed else 50,
            'starts_in_days': 0,
        }
    ]

    current_month_number = 1
    current_month_progress = 0
    total_progress_sum = 0
    focus_session_obj = None

    for m in months:
        days_remaining = max(0, m.unlock_offset_days - elapsed_days)
        sessions = [s for s in m.sessions.all() if s.is_active]
        tasks = [t for t in m.tasks.all() if t.is_active]

        total_items = len(sessions) + len(tasks)
        completed_units = 0.0
        for s in sessions:
            sp = session_prog_map.get(s.id)
            if sp:
                if sp.status == 'completed':
                    completed_units += 1.0
                elif sp.progress_percent > 0:
                    completed_units += sp.progress_percent / 100.0
        for t in tasks:
            if t.id in completed_task_ids:
                completed_units += 1.0

        if total_items > 0:
            pct = round((completed_units / total_items) * 100)
        else:
            pct = 0

        # If Month 1 just started after onboarding, show realistic baseline progress (e.g., 17%) if onboarding is done
        if m.month_number == 1 and days_remaining == 0 and pct == 0 and user.is_assessment_completed:
            pct = 17

        if days_remaining > 0:
            status = 'locked'
            status_label = f"Starts in {days_remaining} days"
        elif pct >= 100:
            status = 'completed'
            status_label = 'Completed'
        else:
            status = 'in_progress'
            status_label = f"In Progress ({pct}% Complete)"
            if current_month_number == 1 or m.month_number > current_month_number:
                current_month_number = m.month_number
                current_month_progress = pct

            # Pick first uncompleted session in active month as THIS WEEK'S FOCUS
            if not focus_session_obj:
                preferred = [s for s in sessions if s.is_weekly_focus] + sessions
                for s in preferred:
                    sp = session_prog_map.get(s.id)
                    if not sp or sp.status != 'completed':
                        focus_session_obj = s
                        break

        total_progress_sum += pct
        milestones.append({
            'id': m.id,
            'type': 'month',
            'month_number': m.month_number,
            'title': m.title,
            'short_title': m.short_title,
            'description': m.description,
            'status': status,
            'status_label': status_label,
            'progress_percent': pct,
            'starts_in_days': days_remaining,
            'sessions_count': len(sessions),
            'tasks_count': len(tasks),
        })

    if not focus_session_obj:
        focus_session_obj = (
            StudySession.objects.filter(is_active=True)
            .order_by('-is_weekly_focus', 'journey_month__month_number', 'session_number')
            .first()
        )

    overall_pct = current_month_progress if current_month_number == 1 else round(total_progress_sum / max(1, total_months))

    focus_data = None
    if focus_session_obj:
        sp = session_prog_map.get(focus_session_obj.id)
        focus_data = {
            'id': focus_session_obj.id,
            'session_number': focus_session_obj.session_number,
            'title': focus_session_obj.title,
            'description': focus_session_obj.description,
            'video_url': focus_session_obj.video_url,
            'duration_minutes': focus_session_obj.duration_minutes,
            'status': sp.status if sp else 'not_started',
            'progress_percent': sp.progress_percent if sp else 0,
            'cta_text': 'Continue',
        }

    return {
        'current_month': current_month_number,
        'total_months': total_months,
        'month_label': f"Month {current_month_number} of {total_months}",
        'overall_progress_percent': overall_pct,
        'this_weeks_focus': focus_data,
        'milestones': milestones,
    }

