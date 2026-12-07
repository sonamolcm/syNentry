from django.urls import re_path

from .views import (
    AssessmentDetailedReportView,
    AssessmentReportView,
    BookmarkedPostsView,
    CancelMembershipPaymentView,
    CareerToolListView,
    ChangePhoneSendOTPView,
    ChangePhoneVerifyOTPView,
    CommunityPostDetailView,
    CommunityPostListCreateView,
    CommunityStoriesView,
    CreateMembershipOrderView,
    HelpSupportView,
    HomeDashboardView,
    InitialAssessmentQuestionsView,
    JourneyMonthDetailView,
    JourneyTimelineView,
    LogoutView,
    MarkAllNotificationsReadView,
    MarkNotificationReadView,
    MembershipPaymentHistoryView,
    MembershipPlanView,
    NotificationListView,
    NotificationSettingsView,
    PathwayListView,
    PostCommentListCreateView,
    ProfileAvatarUploadView,
    ProfileView,
    RegisterAccountView,
    ResendOTPView,
    SaveAssessmentStepAnswerView,
    SelectPathwayView,
    SendOTPView,
    SharePostView,
    StudySessionDetailView,
    StudySessionListView,
    SubmitAssessmentView,
    SuggestedMembersView,
    TaskListView,
    ToggleFollowUserView,
    TogglePostBookmarkView,
    TogglePostLikeView,
    ToggleTaskCompleteView,
    UpdateSessionProgressView,
    UserCVDetailView,
    UserCVListCreateView,
    VerifyMembershipPaymentView,
    VerifyOTPView,
)

# Every route accepts both trailing slash and non-trailing slash (e.g. /api/auth/register and /api/auth/register/)
urlpatterns = [
    # 1. Auth & Onboarding (Screens 1, 2, 3)
    re_path(r'^auth/send-otp/?$', SendOTPView.as_view(), name='auth-send-otp'),
    re_path(r'^auth/resend-otp/?$', ResendOTPView.as_view(), name='auth-resend-otp'),
    re_path(r'^auth/verify-otp/?$', VerifyOTPView.as_view(), name='auth-verify-otp'),
    re_path(r'^auth/register/?$', RegisterAccountView.as_view(), name='auth-register'),
    re_path(r'^auth/logout/?$', LogoutView.as_view(), name='auth-logout'),

    # 2. Membership & Razorpay Payments (Screens 4, 5, 6, 7)
    re_path(r'^membership/plan/?$', MembershipPlanView.as_view(), name='membership-plan'),
    re_path(r'^membership/create-order/?$', CreateMembershipOrderView.as_view(), name='membership-create-order'),
    re_path(r'^membership/verify-payment/?$', VerifyMembershipPaymentView.as_view(), name='membership-verify-payment'),
    re_path(r'^membership/cancel-payment/?$', CancelMembershipPaymentView.as_view(), name='membership-cancel-payment'),
    re_path(r'^membership/history/?$', MembershipPaymentHistoryView.as_view(), name='membership-history'),

    # 3. Pathways (Screen 8)
    re_path(r'^pathways/?$', PathwayListView.as_view(), name='pathway-list'),
    re_path(r'^pathways/select/?$', SelectPathwayView.as_view(), name='pathway-select'),

    # 4. Initial Assessment & Readiness Report (Screens 9 & 10)
    re_path(r'^assessments/initial/?$', InitialAssessmentQuestionsView.as_view(), name='assessment-initial'),
    re_path(r'^assessments/answer/?$', SaveAssessmentStepAnswerView.as_view(), name='assessment-step-answer'),
    re_path(r'^assessments/submit/?$', SubmitAssessmentView.as_view(), name='assessment-submit'),
    re_path(r'^assessments/report/?$', AssessmentReportView.as_view(), name='assessment-report'),
    re_path(r'^assessments/report/detailed/?$', AssessmentDetailedReportView.as_view(), name='assessment-report-detailed'),

    # 5. Home Dashboard, Journey, Studies, Tasks & Tools (Screens 11 & 12)
    re_path(r'^home/dashboard/?$', HomeDashboardView.as_view(), name='home-dashboard'),
    re_path(r'^journey/?$', JourneyTimelineView.as_view(), name='journey-timeline'),
    re_path(r'^journey/months/(?P<month_number>\d+)/?$', JourneyMonthDetailView.as_view(), name='journey-month-detail'),

    re_path(r'^studies/?$', StudySessionListView.as_view(), name='study-session-list'),
    re_path(r'^studies/(?P<pk>\d+)/?$', StudySessionDetailView.as_view(), name='study-session-detail'),
    re_path(r'^studies/(?P<pk>\d+)/progress/?$', UpdateSessionProgressView.as_view(), name='study-session-progress'),

    re_path(r'^tasks/?$', TaskListView.as_view(), name='task-list'),
    re_path(r'^tasks/(?P<pk>\d+)/complete/?$', ToggleTaskCompleteView.as_view(), name='task-complete'),

    re_path(r'^tools/?$', CareerToolListView.as_view(), name='tool-list'),
    re_path(r'^tools/cvs/?$', UserCVListCreateView.as_view(), name='cv-list-create'),
    re_path(r'^tools/cvs/(?P<pk>\d+)/?$', UserCVDetailView.as_view(), name='cv-detail'),

    # 6. Community / Social Feed (Screen 13)
    re_path(r'^community/stories/?$', CommunityStoriesView.as_view(), name='community-stories'),
    re_path(r'^community/posts/?$', CommunityPostListCreateView.as_view(), name='community-posts'),
    re_path(r'^community/posts/(?P<pk>\d+)/?$', CommunityPostDetailView.as_view(), name='community-post-detail'),
    re_path(r'^community/posts/(?P<pk>\d+)/like/?$', TogglePostLikeView.as_view(), name='community-post-like'),
    re_path(r'^community/posts/(?P<pk>\d+)/comments/?$', PostCommentListCreateView.as_view(), name='community-post-comments'),
    re_path(r'^community/posts/(?P<pk>\d+)/share/?$', SharePostView.as_view(), name='community-post-share'),
    re_path(r'^community/posts/(?P<pk>\d+)/bookmark/?$', TogglePostBookmarkView.as_view(), name='community-post-bookmark'),
    re_path(r'^community/bookmarks/?$', BookmarkedPostsView.as_view(), name='community-bookmarks'),
    re_path(r'^community/members/?$', SuggestedMembersView.as_view(), name='community-members'),
    re_path(r'^community/users/(?P<user_id>\d+)/follow/?$', ToggleFollowUserView.as_view(), name='community-user-follow'),

    # 7. Profile, Notifications & Help Support (Screens 1, 2, 11, 13, 14)
    re_path(r'^profile/?$', ProfileView.as_view(), name='profile-detail'),
    re_path(r'^profile/avatar/?$', ProfileAvatarUploadView.as_view(), name='profile-avatar'),
    re_path(r'^profile/notifications-toggle/?$', NotificationSettingsView.as_view(), name='profile-notifications-toggle'),
    re_path(r'^profile/change-phone/send-otp/?$', ChangePhoneSendOTPView.as_view(), name='profile-change-phone-send'),
    re_path(r'^profile/change-phone/verify/?$', ChangePhoneVerifyOTPView.as_view(), name='profile-change-phone-verify'),

    re_path(r'^notifications/?$', NotificationListView.as_view(), name='notification-list'),
    re_path(r'^notifications/(?P<pk>\d+)/read/?$', MarkNotificationReadView.as_view(), name='notification-read'),
    re_path(r'^notifications/read-all/?$', MarkAllNotificationsReadView.as_view(), name='notification-read-all'),

    re_path(r'^support/help/?$', HelpSupportView.as_view(), name='support-help'),
]
