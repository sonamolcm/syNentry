from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase


class SynentryFullFlowAPITest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')

    def test_complete_synentry_user_journey_and_social_features(self):
        # 1. Help & Support (pre-login Screen 1 '? Help')
        help_resp = self.client.get(reverse('support-help'))
        self.assertEqual(help_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(help_resp.data['faqs']), 3)

        # 2. Send OTP (Screen 1)
        resp = self.client.post(
            reverse('auth-send-otp'),
            {'country_code': '+91', 'phone_number': '98765 43210'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        otp_code = resp.data['demo_otp']

        # 3. Verify OTP (Screen 2) -> Returns permanent non-expiring token
        resp = self.client.post(
            '/api/auth/verify-otp',
            {'country_code': '+91', 'phone_number': '9876543210', 'otp': otp_code},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['is_new_user'])
        self.assertEqual(resp.data['onboarding_step'], 'register_profile')
        token = resp.data['token']
        # Direct Authorization header WITHOUT 'Bearer' prefix!
        self.client.credentials(HTTP_AUTHORIZATION=token)

        # 4. Register Account without trailing slash (/api/auth/register)
        resp = self.client.post(
            '/api/auth/register',
            {
                'full_name': 'Aryan Sharma',
                'date_of_birth': '15/08/2002',
                'place': 'Kochi',
                'educational_qualification': 'B.Tech in Computer Science',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['onboarding_step'], 'membership_payment')
        self.assertEqual(resp.data['token'], token)

        # 5. Membership Plan & Cancelled Order -> Paid Order (Screens 4, 5, 6, 7)
        resp = self.client.get(reverse('membership-plan'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(float(resp.data['plan']['fee_inr']), 340.0)

        order1 = self.client.post(reverse('membership-create-order')).data
        cancel_resp = self.client.post(
            reverse('membership-cancel-payment'),
            {'razorpay_order_id': order1['order_id']},
            format='json',
        )
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data['payment']['status'], 'cancelled')

        order2 = self.client.post(reverse('membership-create-order')).data
        pay_resp = self.client.post(
            reverse('membership-verify-payment'),
            {
                'razorpay_order_id': order2['order_id'],
                'payment_method': 'upi',
                'payment_method_detail': 'GPay',
            },
            format='json',
        )
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(pay_resp.data['user']['is_member'])
        self.assertEqual(pay_resp.data['onboarding_step'], 'choose_pathway')

        # 6. Choose Pathway (Screen 8)
        pathways_resp = self.client.get(reverse('pathway-list'))
        self.assertEqual(len(pathways_resp.data['pathways']), 4)
        first_pathway_id = pathways_resp.data['pathways'][0]['id']

        sel_resp = self.client.post(
            reverse('pathway-select'),
            {'pathway_id': first_pathway_id},
            format='json',
        )
        self.assertEqual(sel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(sel_resp.data['onboarding_step'], 'initial_assessment')

        # 7. Initial Assessment Step Save + Submit + Reports (Screens 9 & 10)
        assess_resp = self.client.get(reverse('assessment-initial'))
        self.assertEqual(assess_resp.data['total_steps'], 3)
        q1 = assess_resp.data['questions'][0]
        step_resp = self.client.post(
            reverse('assessment-step-answer'),
            {'question_id': q1['id'], 'selected_option_ids': [q1['options'][0]['id']]},
            format='json',
        )
        self.assertEqual(step_resp.status_code, status.HTTP_200_OK)

        answers_payload = [
            {
                'question_id': q['id'],
                'selected_option_ids': [q['options'][0]['id'], q['options'][2]['id']],
            }
            for q in assess_resp.data['questions']
        ]
        submit_resp = self.client.post(
            reverse('assessment-submit'),
            {'answers': answers_payload},
            format='json',
        )
        self.assertEqual(submit_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(submit_resp.data['onboarding_step'], 'completed')

        det_resp = self.client.get(reverse('assessment-report-detailed'))
        self.assertEqual(det_resp.status_code, status.HTTP_200_OK)
        self.assertIn('category_scores', det_resp.data['detailed_breakdown'])

        # 8. Home Dashboard, Journey, Sessions, Tasks & Tools (Screens 11 & 12)
        home_resp = self.client.get(reverse('home-dashboard'))
        self.assertEqual(home_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(home_resp.data['greeting'], 'Hi, Aryan')
        self.assertEqual(home_resp.data['user']['level_badge'], 'Level 1 • Explorer')

        focus_session_id = home_resp.data['this_weeks_focus']['id']
        prog_resp = self.client.post(
            reverse('study-session-progress', kwargs={'pk': focus_session_id}),
            {'progress_percent': 100},
            format='json',
        )
        self.assertEqual(prog_resp.status_code, status.HTTP_200_OK)

        tasks_resp = self.client.get(reverse('task-list'))
        task_id = tasks_resp.data['tasks'][0]['id']
        task_done_resp = self.client.post(
            reverse('task-complete', kwargs={'pk': task_id}),
            {'is_completed': True, 'submission_note': 'Completed worksheet'},
            format='json',
        )
        self.assertEqual(task_done_resp.status_code, status.HTTP_200_OK)

        # Create AI-verified CV & post in Community (Screen 13)
        cv_resp = self.client.post(
            reverse('cv-list-create'),
            {
                'title': 'Aryan CV 2026',
                'headline': 'Full Stack Developer',
                'skills': ['Python', 'Django', 'MySQL'],
            },
            format='json',
        )
        self.assertEqual(cv_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(cv_resp.data['badge_label'], 'Verified AI')

        stories_resp = self.client.get(reverse('community-stories'))
        self.assertGreaterEqual(len(stories_resp.data['stories']), 4)

        post_create = self.client.post(
            reverse('community-posts'),
            {
                'content': 'Excited to share my new AI-verified CV!',
                'attached_cv_id': cv_resp.data['id'],
            },
            format='json',
        )
        self.assertEqual(post_create.status_code, status.HTTP_201_CREATED)
        post_id = post_create.data['id']

        like_resp = self.client.post(reverse('community-post-like', kwargs={'pk': post_id}))
        self.assertTrue(like_resp.data['is_liked'])
        self.assertEqual(like_resp.data['likes_count'], 1)

        comment_resp = self.client.post(
            reverse('community-post-comments', kwargs={'pk': post_id}),
            {'content': 'Great job!'},
            format='json',
        )
        self.assertEqual(comment_resp.status_code, status.HTTP_201_CREATED)

        bookmark_resp = self.client.post(reverse('community-post-bookmark', kwargs={'pk': post_id}))
        self.assertTrue(bookmark_resp.data['is_bookmarked'])

        # 9. Profile, Notification Toggle & Phone Number Change (Screen 14)
        notif_toggle = self.client.patch(
            reverse('profile-notifications-toggle'),
            {'notifications_enabled': False},
            format='json',
        )
        self.assertFalse(notif_toggle.data['notifications_enabled'])

        send_new_phone = self.client.post(
            reverse('profile-change-phone-send'),
            {'country_code': '+91', 'phone_number': '9988776655'},
            format='json',
        )
        verify_new_phone = self.client.post(
            reverse('profile-change-phone-verify'),
            {
                'country_code': '+91',
                'phone_number': '9988776655',
                'otp': send_new_phone.data['demo_otp'],
            },
            format='json',
        )
        self.assertEqual(verify_new_phone.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_new_phone.data['user']['phone_number'], '9988776655')

        # 10. Explicit Logout invalidates token
        logout_resp = self.client.post('/api/auth/logout')
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        after_logout = self.client.get('/api/profile')
        self.assertEqual(after_logout.status_code, status.HTTP_401_UNAUTHORIZED)


class SynentryAdminDashboardTest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')

    def test_all_aesthetic_admin_dashboard_pages_render(self):
        # Login page loads cleanly
        resp = self.client.get('/dashboard/login/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Authenticate using seeded username + password
        login_resp = self.client.post(
            '/dashboard/login/',
            {'username': 'synentry_admin', 'password': 'admin@555'},
        )
        self.assertEqual(login_resp.status_code, status.HTTP_302_FOUND)

        for path in [
            '/dashboard/',
            '/dashboard/users/',
            '/dashboard/users/?q=Rohit&status=all',
            '/dashboard/payments/',
            '/dashboard/assessments/',
            '/dashboard/journey/',
            '/dashboard/community/',
            '/dashboard/support/',
            '/admin/',
            '/admin/app/user/1/change/',
        ]:
            page_resp = self.client.get(path)
            self.assertEqual(page_resp.status_code, status.HTTP_200_OK, msg=f'Failed on {path}')

        admin_user_page = self.client.get('/admin/app/user/1/change/').content.decode('utf-8')
        self.assertNotIn('id="user-tools"', admin_user_page)
        self.assertNotIn('Toggle theme', admin_user_page)

        users_search_page = self.client.get('/dashboard/users/?q=Rohit').content.decode('utf-8')
        self.assertIn('id="clearSearchBtn"', users_search_page)


class SynentryPhase1RBACAuditExportTest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')
        from app.models import (
            AdminRole,
            CommunityPost,
            MembershipPayment,
            Pathway,
            SupportTicket,
            User,
            UserAssessmentSubmission,
        )

        self.super_admin = User.objects.get(username='synentry_admin')
        self.finance_role = AdminRole.objects.get(slug='finance-admin')

        self.unassigned_staff = User.objects.create_user(
            phone_number='9111111111',
            username='legacy_staff',
            full_name='Legacy Staff',
            password='StaffPassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
        )
        self.finance_staff = User.objects.create_user(
            phone_number='9222222222',
            username='finance_user',
            full_name='Finance User',
            password='FinancePassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            admin_role=self.finance_role,
        )
        self.member_user = User.objects.create_user(
            phone_number='9333333333',
            full_name='Meera Nair',
            place="=CMD|' /C calc'!A0",
            educational_qualification='B.Sc',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=False,
            selected_pathway=Pathway.objects.first(),
        )
        self.payment = MembershipPayment.objects.create(
            user=self.member_user,
            amount=340,
            razorpay_order_id='order_test_rbac_1',
            razorpay_payment_id='pay_test_rbac_1',
            razorpay_signature='secret_sig_must_never_export',
            payment_method='upi',
            payment_method_detail='GPay',
            status='paid',
        )
        self.assessment = UserAssessmentSubmission.objects.create(
            user=self.member_user,
            pathway=Pathway.objects.first(),
            status='completed',
            readiness_score=88,
            key_strengths=['Problem Solving', 'Communication'],
            skill_gaps=['Advanced Tools'],
            recommended_next_steps=['Projects'],
        )
        self.ticket = SupportTicket.objects.create(
            user=self.member_user,
            phone_number='+91 9333333333',
            subject='Invoice copy needed',
            message='Please send invoice.',
            status='open',
        )
        self.post = CommunityPost.objects.first()

    def test_unassigned_staff_safe_transition_and_restrictions(self):
        self.client.post(
            '/dashboard/login/',
            {'username': 'legacy_staff', 'password': 'StaffPassword@123'},
        )
        # Can access Overview in safe read-only mode (not locked out)
        overview_resp = self.client.get('/dashboard/')
        self.assertEqual(overview_resp.status_code, status.HTTP_200_OK)
        self.assertIn('Read-Only Mode', overview_resp.content.decode('utf-8'))

        # Blocked from write/sensitive/export/governance endpoints
        for blocked_url in [
            '/dashboard/users/',
            '/dashboard/payments/',
            '/dashboard/users/export/',
            '/dashboard/payments/export/',
            '/dashboard/assessments/export/',
            '/dashboard/audit-logs/',
            '/dashboard/roles/',
        ]:
            resp = self.client.get(blocked_url)
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, msg=f'Expected 403 for {blocked_url}')

        act_resp = self.client.post(f'/dashboard/users/{self.member_user.id}/activate/')
        self.assertEqual(act_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.member_user.refresh_from_db()
        self.assertFalse(self.member_user.is_member)

    def test_role_specific_navigation_redirect_and_super_admin_protection(self):
        from app.models import AdminRole

        # Role without overview.view should auto-redirect from /dashboard/ to /dashboard/payments/
        payments_only_role = AdminRole.objects.create(
            name='Payments Viewer',
            slug='payments-viewer',
            permissions=['payments.view', 'payments.export'],
            is_active=True,
        )
        self.finance_staff.admin_role = payments_only_role
        self.finance_staff.save(update_fields=['admin_role'])

        self.client.post(
            '/dashboard/login/',
            {'username': 'finance_user', 'password': 'FinancePassword@123'},
        )
        dash_resp = self.client.get('/dashboard/')
        self.assertEqual(dash_resp.status_code, status.HTTP_302_FOUND)
        self.assertEqual(dash_resp['Location'], '/dashboard/payments/')

        pay_resp = self.client.get('/dashboard/payments/')
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK)
        pay_html = pay_resp.content.decode('utf-8')
        self.assertIn('Export CSV', pay_html)
        self.assertNotIn('Roles & Access', pay_html)
        self.assertNotIn('Audit Logs', pay_html)
        self.assertNotIn('Users & Members', pay_html)

        # Restricted staff cannot access or mutate RBAC roles
        self.assertEqual(self.client.get('/dashboard/roles/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post('/dashboard/roles/save/', {'name': 'Hacker Role'}).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                '/dashboard/roles/assign/',
                {'user_id': self.finance_staff.id, 'role_id': self.finance_role.id},
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Payments-only role can export payments CSV, blocked from users/assessments CSV
        self.assertEqual(self.client.get('/dashboard/payments/export/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/dashboard/users/export/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/dashboard/assessments/export/').status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_rbac_audit_immutability_secret_redaction_and_csv_exports(self):
        from django.contrib.admin.sites import site
        from django.core.exceptions import PermissionDenied
        from django.test import RequestFactory
        from app.models import AdminRole, AuditLog

        # Failed login logs safely WITHOUT storing the submitted password
        secret_attempt = 'TopSecretAttempt#999'
        self.client.post(
            '/dashboard/login/',
            {'username': 'bad_actor', 'password': secret_attempt},
        )
        failed_log = AuditLog.objects.filter(action='admin.login_failed').first()
        self.assertIsNotNone(failed_log)
        self.assertEqual(failed_log.actor_identifier, 'bad_actor')
        self.assertNotIn(secret_attempt, failed_log.summary)
        self.assertNotIn(secret_attempt, str(failed_log.changes))

        # Super Admin login & full access including Governance pages
        self.client.post('/dashboard/login/', {'username': 'synentry_admin', 'password': 'admin@555'})
        for path in ['/dashboard/', '/dashboard/roles/', '/dashboard/audit-logs/']:
            self.assertEqual(self.client.get(path).status_code, status.HTTP_200_OK)

        # Super Admin creates role and assigns it; cannot alter superuser via assign
        create_role_resp = self.client.post(
            '/dashboard/roles/save/',
            {
                'name': 'QA Reviewer',
                'description': 'Checks assessments',
                'is_active': 'on',
                'permissions': ['overview.view', 'assessments.view', 'assessments.export'],
            },
        )
        self.assertEqual(create_role_resp.status_code, status.HTTP_302_FOUND)
        qa_role = AdminRole.objects.get(slug='qa-reviewer')

        self.client.post(
            '/dashboard/roles/assign/',
            {'user_id': self.unassigned_staff.id, 'role_id': qa_role.id},
        )
        self.unassigned_staff.refresh_from_db()
        self.assertEqual(self.unassigned_staff.admin_role_id, qa_role.id)

        # Cannot alter superuser status/role via role assign endpoint
        self.client.post(
            '/dashboard/roles/assign/',
            {'user_id': self.super_admin.id, 'revoke_staff': '1'},
        )
        self.super_admin.refresh_from_db()
        self.assertTrue(self.super_admin.is_superuser)
        self.assertTrue(self.super_admin.is_staff)

        # Trigger audited dashboard actions
        self.client.post(f'/dashboard/users/{self.member_user.id}/activate/')
        self.client.post(f'/dashboard/community/posts/{self.post.id}/toggle/')
        self.client.post(f'/dashboard/support/{self.ticket.id}/resolve/')

        # CSV Exports & privacy/formula-injection checks
        users_csv = self.client.get('/dashboard/users/export/?status=all&q=Meera').content.decode('utf-8-sig')
        self.assertIn('Meera Nair', users_csv)
        self.assertIn("'=CMD|' /C calc'!A0", users_csv)
        self.assertNotIn('pbkdf2_', users_csv)

        payments_csv = self.client.get('/dashboard/payments/export/?status=paid').content.decode('utf-8-sig')
        self.assertIn('order_test_rbac_1', payments_csv)
        self.assertNotIn('secret_sig_must_never_export', payments_csv)

        assessments_csv = self.client.get('/dashboard/assessments/export/').content.decode('utf-8-sig')
        self.assertIn('Meera Nair', assessments_csv)
        self.assertIn('88', assessments_csv)

        # Logout recorded
        self.client.post('/dashboard/logout/')

        expected_actions = {
            'admin.login_failed',
            'admin.login',
            'role.create',
            'role.assign',
            'member.activate',
            'post.hide',
            'ticket.resolve',
            'export.users_csv',
            'export.payments_csv',
            'export.assessments_csv',
            'admin.logout',
        }
        recorded_actions = set(AuditLog.objects.values_list('action', flat=True))
        self.assertTrue(expected_actions.issubset(recorded_actions))

        # AuditLog immutability at ORM & Django Admin levels
        sample_log = AuditLog.objects.first()
        sample_log.summary = 'Tampered'
        with self.assertRaises(PermissionDenied):
            sample_log.save()
        with self.assertRaises(PermissionDenied):
            sample_log.delete()
        with self.assertRaises(PermissionDenied):
            AuditLog.objects.all().delete()
        with self.assertRaises(PermissionDenied):
            AuditLog.objects.all().update(summary='Tampered')

        rf = RequestFactory()
        req = rf.get('/admin/app/auditlog/')
        req.user = self.super_admin
        audit_admin = site._registry[AuditLog]
        self.assertTrue(audit_admin.has_view_permission(req))
        self.assertFalse(audit_admin.has_add_permission(req))
        self.assertFalse(audit_admin.has_change_permission(req, sample_log))
        self.assertFalse(audit_admin.has_delete_permission(req, sample_log))

        role_admin = site._registry[AdminRole]
        req.user = self.finance_staff
        self.assertFalse(role_admin.has_module_permission(req))
        self.assertFalse(role_admin.has_change_permission(req, qa_role))


class SynentryDepartmentArchitectureAndSecurityTest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')
        from app.models import AdminRole, CommunityPost, Pathway, User, UserAssessmentSubmission

        self.super_admin = User.objects.get(username='synentry_admin')
        self.pathways = list(Pathway.objects.order_by('order'))
        self.post = CommunityPost.objects.first()

        self.member_p1 = User.objects.create_user(
            phone_number='9444444441',
            full_name='Pathway One Learner',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=False,
            selected_pathway=self.pathways[0],
        )
        self.member_p2 = User.objects.create_user(
            phone_number='9444444442',
            full_name='Pathway Two Learner',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=False,
            selected_pathway=self.pathways[1],
        )
        UserAssessmentSubmission.objects.create(
            user=self.member_p1,
            pathway=self.pathways[0],
            status='completed',
            readiness_score=85,
        )
        self.AdminRole = AdminRole
        self.User = User

    def _create_staff(self, username, phone, role_slug, pathway=None, custom_permissions=None):
        role = self.AdminRole.objects.get(slug=role_slug)
        return self.User.objects.create_user(
            phone_number=phone,
            username=username,
            full_name=username.replace('_', ' ').title(),
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            department=role.department,
            admin_role=role,
            assigned_pathway=pathway,
            custom_permissions=custom_permissions or {},
        )

    def test_super_admin_home_switching_staff_crud_and_logout(self):
        from app.models import AdminRole, AuditLog, User

        login_resp = self.client.post(
            '/dashboard/login/',
            {'username': 'synentry_admin', 'password': 'admin@555'},
        )
        self.assertEqual(login_resp.status_code, status.HTTP_302_FOUND)
        self.assertEqual(login_resp['Location'], '/dashboard/')

        home_resp = self.client.get('/dashboard/')
        self.assertEqual(home_resp.status_code, status.HTTP_200_OK)
        home_html = home_resp.content.decode('utf-8')
        for title in [
            'Growth &amp; Acquisition',
            'Community Operations',
            'Payments &amp; Finance',
            'Academic &amp; Pathway',
            'Entrance &amp; Admissions',
            'Leadership',
        ]:
            self.assertIn(title, home_html)
        self.assertIn('Open Dashboard', home_html)
        self.assertIn('Logout', home_html)

        # Navigate across all 6 department dashboards + real sections in same session without re-login
        dept_checks = [
            ('growth', 'Growth &amp; Acquisition', 'Conversion Analytics', '/dashboard/dept/growth/analytics/'),
            ('community', 'Community Operations', 'Engagement Monitoring', '/dashboard/dept/community/engagement/'),
            ('finance', 'Payments &amp; Finance', 'Member Payments', '/dashboard/dept/finance/member-payments/'),
            ('academic', 'Academic &amp; Pathway', 'Pathways', '/dashboard/dept/academic/pathways/'),
            ('admissions', 'Entrance &amp; Admissions', 'Eligible Members', '/dashboard/dept/admissions/eligible/'),
            ('leadership', 'Leadership', 'Operational Risks', '/dashboard/dept/leadership/risks/'),
        ]
        for dept_slug, expected_title, sidebar_label, section_url in dept_checks:
            dept_resp = self.client.get(f'/dashboard/dept/{dept_slug}/')
            self.assertEqual(dept_resp.status_code, status.HTTP_200_OK, msg=f'Failed on {dept_slug}')
            dept_html = dept_resp.content.decode('utf-8')
            self.assertIn(expected_title, dept_html)
            self.assertIn(sidebar_label, dept_html)
            self.assertIn('Back to Super Admin Dashboard', dept_html)
            self.assertIn('Logout', dept_html)

            sec_resp = self.client.get(section_url)
            self.assertEqual(sec_resp.status_code, status.HTTP_200_OK, msg=f'Failed section {section_url}')

        # Super Admin returns to Home and remains authenticated
        back_home = self.client.get('/dashboard/')
        self.assertEqual(back_home.status_code, status.HTTP_200_OK)

        # Create staff account, edit staff, deactivate & reactivate
        growth_role = AdminRole.objects.get(slug='growth-staff')
        self.client.post(
            '/dashboard/roles/assign/',
            {
                'mode': 'create_staff',
                'username': 'new_growth_staff',
                'phone_number': '9555555551',
                'full_name': 'Growth Operator',
                'password': 'StaffPass@123',
                'department': 'growth',
                'role_id': growth_role.id,
                'grant_permissions': ['users.export'],
            },
        )
        created_staff = User.objects.get(username='new_growth_staff')
        self.assertEqual(created_staff.effective_department, 'growth')
        self.assertTrue(created_staff.has_admin_perm('users.export'))

        self.client.post(
            '/dashboard/roles/assign/',
            {
                'mode': 'edit_staff',
                'user_id': created_staff.id,
                'username': 'new_growth_staff',
                'phone_number': '9555555551',
                'full_name': 'Growth Lead Updated',
                'department': 'growth',
                'role_id': growth_role.id,
                'is_active': 'on',
                'grant_permissions': ['users.export'],
                'revoke_permissions': ['users.export'],
            },
        )
        created_staff.refresh_from_db()
        self.assertEqual(created_staff.full_name, 'Growth Lead Updated')
        self.assertFalse(created_staff.has_admin_perm('users.export'))

        self.client.post(
            '/dashboard/roles/assign/',
            {'mode': 'toggle_active', 'user_id': created_staff.id},
        )
        created_staff.refresh_from_db()
        self.assertFalse(created_staff.is_active)

        # Super Admin full access MUST NEVER be restricted by custom_permissions
        self.super_admin.custom_permissions = {'revoke': ['users.view', 'payments.view']}
        self.super_admin.save(update_fields=['custom_permissions'])
        self.assertTrue(self.super_admin.has_admin_perm('users.view'))
        self.assertEqual(self.client.get('/dashboard/users/').status_code, status.HTTP_200_OK)

        # Audit logs contain actor_role & redact passwords
        audit_resp = self.client.get('/dashboard/audit-logs/')
        self.assertEqual(audit_resp.status_code, status.HTTP_200_OK)
        self.assertIn('Super Admin', audit_resp.content.decode('utf-8'))
        latest_staff_log = AuditLog.objects.filter(action='staff.create').first()
        self.assertIsNotNone(latest_staff_log)
        self.assertEqual(latest_staff_log.actor_role, 'Super Admin')
        self.assertNotIn('StaffPass@123', str(latest_staff_log.changes))

        # Logout invalidates session
        self.client.get('/dashboard/logout/')
        after_logout = self.client.get('/dashboard/')
        self.assertEqual(after_logout.status_code, status.HTTP_302_FOUND)
        self.assertIn('/dashboard/login/', after_logout['Location'])

    def test_all_six_department_admins_isolation_and_legacy_preservation(self):
        # Verify legacy roles preserved without expanding delete privileges
        fin_role = self.AdminRole.objects.get(slug='finance-admin')
        analyst_role = self.AdminRole.objects.get(slug='operations-analyst')
        self.assertEqual(fin_role.department, 'finance')
        self.assertEqual(analyst_role.department, 'leadership')
        self.assertNotIn('payments.delete', fin_role.permissions)
        self.assertNotIn('users.edit', analyst_role.permissions)

        dept_admins = [
            ('growth', 'growth-admin', '9666666601', 'Conversion Analytics'),
            ('community', 'community-moderator', '9666666602', 'Discussions &amp; Moderation'),
            ('finance', 'finance-admin', '9666666603', 'Payment Ledger'),
            ('academic', 'curriculum-manager', '9666666604', 'Curriculum &amp; Modules'),
            ('admissions', 'admissions-admin', '9666666605', 'Eligible Members'),
            ('leadership', 'leadership-admin', '9666666606', 'Operational Risks'),
        ]
        all_depts = [d[0] for d in dept_admins]

        for dept, role_slug, phone, expected_sidebar in dept_admins:
            uname = f'admin_{dept}'
            self._create_staff(uname, phone, role_slug)
            self.client.logout()
            login_resp = self.client.post(
                '/dashboard/login/',
                {'username': uname, 'password': 'DeptPassword@123'},
            )
            self.assertEqual(login_resp.status_code, status.HTTP_302_FOUND)
            self.assertIn(f'/dashboard/dept/{dept}/', login_resp['Location'])

            home_resp = self.client.get(login_resp['Location'])
            self.assertEqual(home_resp.status_code, status.HTTP_200_OK)
            html = home_resp.content.decode('utf-8')
            self.assertIn(expected_sidebar, html)
            self.assertNotIn('Back to Admin Home', html)
            self.assertIn('Logout', html)

            # Blocked from Super Admin Home & Global Governance
            self.assertEqual(self.client.get('/dashboard/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get('/dashboard/super-admin/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get('/dashboard/roles/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(
                self.client.post('/dashboard/roles/save/', {'name': 'Escalated'}).status_code,
                status.HTTP_403_FORBIDDEN,
            )

            # Blocked from all other 5 department dashboards
            for other_dept in all_depts:
                if other_dept != dept:
                    self.assertEqual(
                        self.client.get(f'/dashboard/dept/{other_dept}/').status_code,
                        status.HTTP_403_FORBIDDEN,
                        msg=f'{uname} unexpectedly accessed {other_dept}',
                    )

    def test_department_staff_override_precedence_scoping_and_deactivation(self):
        # Revoke MUST take precedence over Grant AND Role permission
        staff = self._create_staff(
            'scoped_comm_staff',
            '9777777701',
            'community-staff',
            pathway=self.pathways[0],
            custom_permissions={
                'grant': ['users.export', 'users.approve'],
                'revoke': ['users.approve', 'support.view'],
            },
        )
        self.assertTrue(staff.has_admin_perm('users.view'))
        self.assertTrue(staff.has_admin_perm('users.export'))
        self.assertFalse(staff.has_admin_perm('users.approve'))
        self.assertFalse(staff.has_admin_perm('support.view'))

        self.client.post(
            '/dashboard/login/',
            {'username': 'scoped_comm_staff', 'password': 'DeptPassword@123'},
        )
        # Support was revoked -> 403
        self.assertEqual(self.client.get('/dashboard/support/?dept=community').status_code, status.HTTP_403_FORBIDDEN)
        # Cross-dept query param tampering -> 403
        self.assertEqual(self.client.get('/dashboard/users/?dept=growth').status_code, status.HTTP_403_FORBIDDEN)
        # Users list scoped only to Pathway 1
        users_html = self.client.get('/dashboard/users/?dept=community').content.decode('utf-8')
        self.assertIn('Pathway One Learner', users_html)
        self.assertNotIn('Pathway Two Learner', users_html)

        # Granting users.approve (removing from revoke) still blocks out-of-scope member activation
        staff.custom_permissions = {'grant': ['users.approve'], 'revoke': ['support.view']}
        staff.save(update_fields=['custom_permissions'])
        out_of_scope_resp = self.client.post(f'/dashboard/users/{self.member_p2.id}/activate/')
        self.assertEqual(out_of_scope_resp.status_code, status.HTTP_403_FORBIDDEN)
        in_scope_resp = self.client.post(f'/dashboard/users/{self.member_p1.id}/activate/')
        self.assertEqual(in_scope_resp.status_code, status.HTTP_302_FOUND)
        self.member_p1.refresh_from_db()
        self.assertTrue(self.member_p1.is_member)

        # Staff cannot change own role or permissions
        self.assertEqual(
            self.client.post(
                '/dashboard/roles/assign/',
                {'mode': 'edit_staff', 'user_id': staff.id, 'department': 'leadership'},
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Deactivating staff kills dashboard access immediately
        staff.is_active = False
        staff.save(update_fields=['is_active'])
        blocked = self.client.get('/dashboard/users/?dept=community')
        self.assertEqual(blocked.status_code, status.HTTP_302_FOUND)
        self.assertIn('/dashboard/login/', blocked['Location'])

    def test_django_admin_rbac_and_publish_never_grants_edit(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        from app.models import CommunityPost, OTPVerification, User

        publish_only_role = self.AdminRole.objects.create(
            name='Community Publisher Only',
            slug='community-publisher-only',
            department='community',
            role_type='department_staff',
            permissions=['community.view', 'community.publish'],
            is_active=True,
        )
        publisher = self.User.objects.create_user(
            phone_number='9888888801',
            username='comm_publisher',
            full_name='Publisher Only',
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            department='community',
            admin_role=publish_only_role,
        )

        rf = RequestFactory()
        req = rf.get(f'/admin/app/communitypost/{self.post.id}/change/')
        req.user = publisher
        post_admin = site._registry[CommunityPost]
        self.assertTrue(post_admin.has_view_permission(req, self.post))
        self.assertTrue(post_admin.has_publish_visibility_permission(req))
        # Mandatory Correction #1: publish permission alone MUST NOT grant change form access
        self.assertFalse(post_admin.has_change_permission(req, self.post))
        self.assertFalse(post_admin.has_add_permission(req))
        self.assertFalse(post_admin.has_delete_permission(req, self.post))

        # OTPVerification is strictly Super Admin only
        otp_admin = site._registry[OTPVerification]
        self.assertFalse(otp_admin.has_module_permission(req))

        # Non-superuser with publish (but no edit) sees read-only Django Admin view and is blocked from saving changes
        self.client.post('/dashboard/login/', {'username': 'comm_publisher', 'password': 'DeptPassword@123'})
        admin_view_only = self.client.get(f'/admin/app/communitypost/{self.post.id}/change/')
        self.assertEqual(admin_view_only.status_code, status.HTTP_200_OK)
        self.assertNotIn('name="_save"', admin_view_only.content.decode('utf-8'))
        admin_post_change = self.client.post(
            f'/admin/app/communitypost/{self.post.id}/change/',
            {'content': 'Tampered via admin form', 'author': self.post.author_id},
        )
        self.assertEqual(admin_post_change.status_code, status.HTTP_403_FORBIDDEN)
        # Dedicated dashboard publish toggle IS permitted
        toggle_resp = self.client.post(f'/dashboard/community/posts/{self.post.id}/toggle/')
        self.assertEqual(toggle_resp.status_code, status.HTTP_302_FOUND)

        # UserAdmin locks privilege escalation fields for non-superusers with users.edit
        editor_role = self.AdminRole.objects.create(
            name='Growth User Editor',
            slug='growth-user-editor',
            department='growth',
            role_type='department_staff',
            permissions=['users.view', 'users.edit'],
            is_active=True,
        )
        user_editor = self.User.objects.create_user(
            phone_number='9888888802',
            username='growth_editor',
            full_name='Growth Editor',
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            department='growth',
            admin_role=editor_role,
        )
        req.user = user_editor
        user_admin = site._registry[User]
        readonly = user_admin.get_readonly_fields(req, self.member_p1)
        for locked_field in ('is_superuser', 'is_staff', 'admin_role', 'department', 'custom_permissions'):
            self.assertIn(locked_field, readonly)
        self.assertFalse(user_admin.has_change_permission(req, self.super_admin))
        self.assertFalse(post_admin.has_module_permission(req))


class SynentryFollowUpAdminAndSeedSecurityTest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')
        from app.models import AdminRole, Pathway, User

        self.AdminRole = AdminRole
        self.Pathway = Pathway
        self.User = User
        self.super_admin = User.objects.get(username='synentry_admin')
        self.pathways = list(Pathway.objects.order_by('order'))

    def _make_staff(self, username, phone, dept, perms, assigned_pathway=None):
        role = self.AdminRole.objects.create(
            name=f'Role {username}',
            slug=f'role-{username}',
            department=dept,
            role_type='department_staff',
            permissions=perms,
            is_active=True,
        )
        return self.User.objects.create_user(
            phone_number=phone,
            username=username,
            full_name=username,
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            department=dept,
            admin_role=role,
            assigned_pathway=assigned_pathway,
        )

    def test_admin_publish_and_unpublish_actions_audit_metadata_and_blocks(self):
        from app.models import AuditLog, CommunityPost

        p1 = CommunityPost.objects.create(author=self.super_admin, content='Post A', is_active=True)
        p2 = CommunityPost.objects.create(author=self.super_admin, content='Post B', is_active=False)

        pub_staff = self._make_staff('act_pub', '9911000001', 'community', ['community.view', 'community.publish'])
        view_staff = self._make_staff('act_view', '9911000002', 'community', ['community.view'])
        fin_staff = self._make_staff('act_fin', '9911000003', 'finance', ['payments.view', 'payments.edit'])

        # 1. Single-record unpublish sets target_id, sample_ids, count=1, truncated=False, actor_role
        self.client.force_login(pub_staff)
        resp_single = self.client.post(
            '/admin/app/communitypost/',
            {'action': 'unpublish_selected', '_selected_action': [str(p1.id)]},
        )
        self.assertEqual(resp_single.status_code, status.HTTP_302_FOUND)
        p1.refresh_from_db()
        self.assertFalse(p1.is_active)

        log_single = AuditLog.objects.filter(action='community.unpublish').first()
        self.assertIsNotNone(log_single)
        self.assertEqual(log_single.target_id, str(p1.id))
        self.assertEqual(log_single.changes['count'], 1)
        self.assertEqual(log_single.changes['sample_ids'], [str(p1.id)])
        self.assertFalse(log_single.changes['truncated'])
        self.assertIn('Community Operations', log_single.actor_role)

        # 2. Multi-record publish clears target_id and lists all sample_ids
        resp_multi = self.client.post(
            '/admin/app/communitypost/',
            {'action': 'publish_selected', '_selected_action': [str(p1.id), str(p2.id)]},
        )
        self.assertEqual(resp_multi.status_code, status.HTTP_302_FOUND)
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertTrue(p1.is_active)
        self.assertTrue(p2.is_active)

        log_multi = AuditLog.objects.filter(action='community.publish').first()
        self.assertIsNotNone(log_multi)
        self.assertEqual(log_multi.target_id, '')
        self.assertEqual(log_multi.changes['count'], 2)
        self.assertEqual(set(log_multi.changes['sample_ids']), {str(p1.id), str(p2.id)})
        self.assertFalse(log_multi.changes['truncated'])

        # 3. >100 records caps sample_ids at 100 and sets truncated=True
        CommunityPost.objects.bulk_create(
            [CommunityPost(author=self.super_admin, content=f'Bulk {i}', is_active=True) for i in range(102)]
        )
        bulk_ids = [
            str(pk)
            for pk in CommunityPost.objects.filter(content__startswith='Bulk ').values_list('id', flat=True)
        ]
        resp_trunc = self.client.post(
            '/admin/app/communitypost/',
            {'action': 'unpublish_selected', '_selected_action': bulk_ids},
        )
        self.assertEqual(resp_trunc.status_code, status.HTTP_302_FOUND)
        log_trunc = AuditLog.objects.filter(action='community.unpublish').first()
        self.assertEqual(log_trunc.target_id, '')
        self.assertEqual(log_trunc.changes['count'], 102)
        self.assertEqual(len(log_trunc.changes['sample_ids']), 100)
        self.assertTrue(log_trunc.changes['truncated'])

        # 4. Unauthorized same-dept view-only user cannot trigger publish/unpublish
        self.client.force_login(view_staff)
        before_cnt = AuditLog.objects.filter(action='community.unpublish').count()
        self.client.post(
            '/admin/app/communitypost/',
            {'action': 'unpublish_selected', '_selected_action': [str(p1.id)]},
        )
        p1.refresh_from_db()
        self.assertTrue(p1.is_active)
        self.assertEqual(AuditLog.objects.filter(action='community.unpublish').count(), before_cnt)

        # 5. Cross-department user receives 403
        self.client.force_login(fin_staff)
        resp_fin = self.client.post(
            '/admin/app/communitypost/',
            {'action': 'unpublish_selected', '_selected_action': [str(p1.id)]},
        )
        self.assertEqual(resp_fin.status_code, status.HTTP_403_FORBIDDEN)
        p1.refresh_from_db()
        self.assertTrue(p1.is_active)

    def test_admin_bulk_delete_queryset_audit_and_mixed_staff_protection(self):
        from app.models import AuditLog, CommunityPost, User

        p1 = CommunityPost.objects.create(author=self.super_admin, content='SecretContent#ShouldNotLog', is_active=True)
        p2 = CommunityPost.objects.create(author=self.super_admin, content='DeleteTarget2', is_active=True)

        no_del_staff = self._make_staff(
            'no_del_comm',
            '9911000010',
            'community',
            ['community.view', 'community.edit', 'community.publish'],
        )
        del_staff = self._make_staff('del_comm', '9911000011', 'community', ['community.view', 'community.delete'])

        # Without community.delete -> delete_selected is rejected & no audit row written
        self.client.force_login(no_del_staff)
        self.client.post(
            '/admin/app/communitypost/',
            {'action': 'delete_selected', '_selected_action': [str(p1.id), str(p2.id)], 'post': 'yes'},
        )
        self.assertTrue(CommunityPost.objects.filter(pk=p1.id).exists())
        self.assertEqual(AuditLog.objects.filter(action='admin.model_bulk_delete').count(), 0)

        # With community.delete -> deletes and logs metadata without object repr or secrets
        self.client.force_login(del_staff)
        del_resp = self.client.post(
            '/admin/app/communitypost/',
            {'action': 'delete_selected', '_selected_action': [str(p1.id), str(p2.id)], 'post': 'yes'},
        )
        self.assertEqual(del_resp.status_code, status.HTTP_302_FOUND)
        self.assertFalse(CommunityPost.objects.filter(pk__in=[p1.id, p2.id]).exists())

        bulk_log = AuditLog.objects.filter(action='admin.model_bulk_delete').first()
        self.assertIsNotNone(bulk_log)
        self.assertEqual(bulk_log.module, 'community')
        self.assertEqual(bulk_log.target_type, 'CommunityPost')
        self.assertEqual(bulk_log.target_repr, '')
        self.assertEqual(bulk_log.changes['deleted_count'], 2)
        self.assertEqual(set(bulk_log.changes['sample_ids']), {str(p1.id), str(p2.id)})
        self.assertFalse(bulk_log.changes['truncated'])
        self.assertNotIn('SecretContent#ShouldNotLog', bulk_log.summary)
        self.assertNotIn('SecretContent#ShouldNotLog', str(bulk_log.changes))
        self.assertIn('Community Operations', bulk_log.actor_role)

        # UserAdmin blocks editing or mixed bulk-deleting is_staff=True / is_superuser=True accounts
        regular_member = User.objects.create_user(phone_number='9911000099', full_name='Regular Member')
        user_mgr = self._make_staff(
            'comm_user_mgr',
            '9911000012',
            'community',
            ['users.view', 'users.edit', 'users.delete'],
        )
        self.client.force_login(user_mgr)

        # Cannot POST edit to another staff user
        staff_edit_resp = self.client.post(
            f'/admin/app/user/{del_staff.id}/change/',
            {'phone_number': del_staff.phone_number, 'country_code': '+91', 'full_name': 'Hacked'},
        )
        self.assertEqual(staff_edit_resp.status_code, status.HTTP_403_FORBIDDEN)

        # Mixed selection [regular_member, staff colleague] -> 403 AND neither deleted AND no bulk delete log
        logs_before = AuditLog.objects.filter(action='admin.model_bulk_delete', target_type='User').count()
        mixed_staff_resp = self.client.post(
            '/admin/app/user/',
            {'action': 'delete_selected', '_selected_action': [str(regular_member.id), str(del_staff.id)], 'post': 'yes'},
        )
        self.assertEqual(mixed_staff_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(User.objects.filter(pk=regular_member.id).exists())
        self.assertTrue(User.objects.filter(pk=del_staff.id).exists())
        self.assertEqual(
            AuditLog.objects.filter(action='admin.model_bulk_delete', target_type='User').count(),
            logs_before,
        )

        # Mixed selection [regular_member, super_admin] -> 403 AND neither deleted
        mixed_su_resp = self.client.post(
            '/admin/app/user/',
            {
                'action': 'delete_selected',
                '_selected_action': [str(regular_member.id), str(self.super_admin.id)],
                'post': 'yes',
            },
        )
        self.assertEqual(mixed_su_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(User.objects.filter(pk=regular_member.id).exists())
        self.assertTrue(User.objects.filter(pk=self.super_admin.id).exists())

    def test_assessment_option_inline_granular_rbac_and_pathway_scope(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        from app.admin import AssessmentOptionInline
        from app.models import AssessmentQuestion

        q_p1 = AssessmentQuestion.objects.create(pathway=self.pathways[0], step_number=1, question_text='P1 Q?')
        q_p2 = AssessmentQuestion.objects.create(pathway=self.pathways[1], step_number=1, question_text='P2 Q?')

        inline = AssessmentOptionInline(AssessmentQuestion, site)

        rf = RequestFactory()
        req = rf.get('/admin/app/assessmentquestion/add/')

        # 1. Read-only (assessments.view only) -> view=True, add/change/delete=False
        view_only = self._make_staff('acad_view', '9911000020', 'academic', ['assessments.view'])
        req.user = view_only
        self.assertTrue(inline.has_view_permission(req, q_p1))
        self.assertFalse(inline.has_add_permission(req, None))
        self.assertFalse(inline.has_add_permission(req, q_p1))
        self.assertFalse(inline.has_change_permission(req, q_p1))
        self.assertFalse(inline.has_delete_permission(req, q_p1))

        self.client.force_login(view_only)
        ro_html = self.client.get(f'/admin/app/assessmentquestion/{q_p1.id}/change/').content.decode('utf-8')
        self.assertNotIn('name="_save"', ro_html)

        # 2. assessments.create (without assessments.edit) -> add=True, change=False
        creator_only = self._make_staff(
            'acad_creator',
            '9911000021',
            'academic',
            ['assessments.view', 'assessments.create'],
        )
        req.user = creator_only
        self.assertTrue(inline.has_add_permission(req, None))
        self.assertFalse(inline.has_change_permission(req, q_p1))
        self.assertFalse(inline.has_delete_permission(req, q_p1))

        # 3. assessments.edit (without assessments.create) -> change=True, add=False
        editor_only = self._make_staff(
            'acad_editor',
            '9911000022',
            'academic',
            ['assessments.view', 'assessments.edit'],
        )
        req.user = editor_only
        self.assertFalse(inline.has_add_permission(req, q_p1))
        self.assertTrue(inline.has_change_permission(req, q_p1))
        self.assertFalse(inline.has_delete_permission(req, q_p1))

        # 4. assessments.delete -> delete=True, change=False
        deleter_only = self._make_staff(
            'acad_deleter',
            '9911000023',
            'academic',
            ['assessments.view', 'assessments.delete'],
        )
        req.user = deleter_only
        self.assertTrue(inline.has_delete_permission(req, q_p1))
        self.assertFalse(inline.has_change_permission(req, q_p1))

        # 5. assigned_pathway scope blocks Pathway 2 question for Pathway 1 staff
        scoped_admin = self._make_staff(
            'acad_p1',
            '9911000024',
            'academic',
            ['assessments.view', 'assessments.create', 'assessments.edit', 'assessments.delete'],
            assigned_pathway=self.pathways[0],
        )
        req.user = scoped_admin
        self.assertTrue(inline.has_view_permission(req, q_p1))
        self.assertTrue(inline.has_add_permission(req, q_p1))
        self.assertTrue(inline.has_change_permission(req, q_p1))
        self.assertTrue(inline.has_delete_permission(req, q_p1))
        self.assertFalse(inline.has_view_permission(req, q_p2))
        self.assertFalse(inline.has_add_permission(req, q_p2))
        self.assertFalse(inline.has_change_permission(req, q_p2))
        self.assertFalse(inline.has_delete_permission(req, q_p2))

        # 6. Cross-department user -> all False
        fin_user = self._make_staff('fin_inline', '9911000025', 'finance', ['payments.view', 'assessments.edit'])
        req.user = fin_user
        self.assertFalse(inline.has_view_permission(req, q_p1))
        self.assertFalse(inline.has_add_permission(req, None))
        self.assertFalse(inline.has_change_permission(req, q_p1))
        self.assertFalse(inline.has_delete_permission(req, q_p1))

    def test_seed_synentry_preserves_existing_super_admin_and_requires_env_password(self):
        import os
        import sys
        from unittest.mock import patch
        from django.core.management.base import CommandError

        # 1. Existing Super Admin username & password must NEVER be changed by repeated seed runs
        self.super_admin.username = 'chief_super_admin'
        self.super_admin.set_password('VaultCustomPass#2026')
        self.super_admin.save()

        call_command('seed_synentry')
        call_command('seed_synentry')

        self.super_admin.refresh_from_db()
        self.assertEqual(self.User.objects.filter(is_superuser=True).count(), 1)
        self.assertEqual(self.super_admin.username, 'chief_super_admin')
        self.assertTrue(self.super_admin.check_password('VaultCustomPass#2026'))
        self.assertFalse(self.super_admin.check_password('admin@555'))

        # 2. Outside test argv, creating a new Super Admin requires SUPERADMIN_INITIAL_PASSWORD
        self.User.objects.filter(is_superuser=True).delete()
        clean_env = {k: v for k, v in os.environ.items() if k != 'SUPERADMIN_INITIAL_PASSWORD'}
        with patch.dict(os.environ, clean_env, clear=True):
            with patch.object(sys, 'argv', ['manage.py', 'seed_synentry']):
                with self.assertRaises(CommandError):
                    call_command('seed_synentry')
        self.assertEqual(self.User.objects.filter(is_superuser=True).count(), 0)

        # 3. Providing SUPERADMIN_INITIAL_PASSWORD creates the Super Admin once with that password
        with patch.dict(os.environ, {**clean_env, 'SUPERADMIN_INITIAL_PASSWORD': 'ExplicitInitPass#777'}, clear=True):
            with patch.object(sys, 'argv', ['manage.py', 'seed_synentry']):
                call_command('seed_synentry')
        new_su = self.User.objects.filter(is_superuser=True).first()
        self.assertIsNotNone(new_su)
        self.assertTrue(new_su.check_password('ExplicitInitPass#777'))

    def test_super_admin_and_six_department_dashboard_colour_themes(self):
        # Super Admin Home retains original purple theme (theme-super-admin)
        self.client.force_login(self.super_admin)
        home_html = self.client.get('/dashboard/').content.decode('utf-8')
        self.assertIn('<body class="theme-super-admin">', home_html)
        self.assertIn('body.theme-growth', home_html)
        self.assertIn('body.theme-leadership', home_html)

        # Super Admin opening each of the 6 department dashboards receives each department theme
        for dept_slug in ('growth', 'community', 'finance', 'academic', 'admissions', 'leadership'):
            resp = self.client.get(f'/dashboard/dept/{dept_slug}/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertIn(f'<body class="theme-{dept_slug}">', resp.content.decode('utf-8'))

        # Department Admin automatically receives their authenticated department theme (ignores query param tampering)
        dept_roles = [
            ('growth', 'growth-admin', '9922000001'),
            ('community', 'community-moderator', '9922000002'),
            ('finance', 'finance-admin', '9922000003'),
            ('academic', 'curriculum-manager', '9922000004'),
            ('admissions', 'admissions-admin', '9922000005'),
            ('leadership', 'leadership-admin', '9922000006'),
        ]
        for dept_slug, role_slug, phone in dept_roles:
            role = self.AdminRole.objects.get(slug=role_slug)
            staff = self.User.objects.create_user(
                phone_number=phone,
                username=f'theme_{dept_slug}',
                password='DeptPassword@123',
                is_staff=True,
                is_superuser=False,
                department=dept_slug,
                admin_role=role,
            )
            self.client.force_login(staff)
            resp = self.client.get(f'/dashboard/dept/{dept_slug}/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertIn(f'<body class="theme-{dept_slug}">', resp.content.decode('utf-8'))
            # Attempting to override theme/department via query param on another dept is rejected
            other_dept = 'finance' if dept_slug != 'finance' else 'growth'
            self.assertEqual(
                self.client.get(f'/dashboard/dept/{other_dept}/').status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_department_overviews_new_sections_leadership_confidentiality_and_timeline(self):
        from app.models import MembershipPayment, SupportTicket, User

        # Create realistic member records: one reconciled paid member, one paid-but-inactive mismatch, one manual member
        paid_member = User.objects.create_user(
            phone_number='9933000001',
            full_name='Timeline Paid Member',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=True,
            career_pass_id='SYN-2026-TL0001',
            selected_pathway=self.pathways[0],
            is_assessment_completed=False,
        )
        unactivated_payer = User.objects.create_user(
            phone_number='9933000002',
            full_name='Paid But Inactive',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=False,
            selected_pathway=self.pathways[1],
        )
        MembershipPayment.objects.create(
            user=paid_member,
            amount=340,
            razorpay_order_id='order_timeline_secret_99',
            razorpay_payment_id='pay_timeline_secret_99',
            payment_method='upi',
            status='paid',
        )
        MembershipPayment.objects.create(
            user=unactivated_payer,
            amount=340,
            razorpay_order_id='order_mismatch_88',
            razorpay_payment_id='pay_mismatch_88',
            payment_method='card',
            status='paid',
        )
        SupportTicket.objects.create(
            user=paid_member,
            phone_number='+91 9933000001',
            subject='Confidential support issue #77',
            message='Private help message',
            status='open',
        )

        # 1. Super Admin verifies all 6 department-specific overviews & new sections
        self.client.force_login(self.super_admin)
        growth_html = self.client.get('/dashboard/dept/growth/').content.decode('utf-8')
        self.assertIn('Checkout Starts', growth_html)
        self.assertNotIn('Total Revenue', growth_html)

        comm_html = self.client.get('/dashboard/dept/community/').content.decode('utf-8')
        self.assertIn('Paid Active Members', comm_html)
        self.assertNotIn('Total Revenue', comm_html)

        followups_resp = self.client.get('/dashboard/dept/community/follow-ups/')
        self.assertEqual(followups_resp.status_code, status.HTTP_200_OK)
        self.assertIn('Timeline Paid Member', followups_resp.content.decode('utf-8'))

        fin_html = self.client.get('/dashboard/dept/finance/').content.decode('utf-8')
        self.assertIn('Successful Payments', fin_html)
        self.assertNotIn('Community Posts', fin_html)

        receipts_resp = self.client.get('/dashboard/dept/finance/receipts/')
        self.assertEqual(receipts_resp.status_code, status.HTTP_200_OK)
        self.assertIn('SYN-RCPT-', receipts_resp.content.decode('utf-8'))

        recon_resp = self.client.get('/dashboard/dept/finance/reconciliation/')
        self.assertEqual(recon_resp.status_code, status.HTTP_200_OK)
        self.assertIn('order_mismatch_88', recon_resp.content.decode('utf-8'))

        admissions_html = self.client.get('/dashboard/dept/admissions/').content.decode('utf-8')
        self.assertIn('Eligible Candidate Pool', admissions_html)
        self.assertIn('Pending (0 / 1,500)', admissions_html)
        self.assertIn('Pending (0 / 120)', admissions_html)

        lead_html = self.client.get('/dashboard/dept/leadership/').content.decode('utf-8')
        self.assertIn('5,000', lead_html)
        self.assertIn('Pending (Phase 3)', lead_html)

        leakage_resp = self.client.get('/dashboard/dept/leadership/funnel-leakage/')
        self.assertEqual(leakage_resp.status_code, status.HTTP_200_OK)
        self.assertIn('Drop-Off (Leakage)', leakage_resp.content.decode('utf-8'))

        # Super Admin timeline shows BOTH payments & support
        su_tl = self.client.get(f'/dashboard/users/{paid_member.id}/timeline/').content.decode('utf-8')
        self.assertIn('pay_timeline_secret_99', su_tl)
        self.assertIn('Confidential support issue #77', su_tl)

        # 2. Leadership confidentiality: blocked from raw payments & support in BOTH /dashboard/ and /admin/
        lead_role = self.AdminRole.objects.get(slug='leadership-admin')
        lead_user = User.objects.create_user(
            phone_number='9933000010',
            username='lead_conf_test',
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            department='leadership',
            admin_role=lead_role,
        )
        self.client.force_login(lead_user)
        for blocked_path in [
            '/dashboard/payments/',
            '/dashboard/payments/export/',
            '/dashboard/support/',
            '/admin/app/membershippayment/',
            '/admin/app/supportticket/',
        ]:
            self.assertEqual(
                self.client.get(blocked_path).status_code,
                status.HTTP_403_FORBIDDEN,
                msg=f'Leadership unexpectedly accessed {blocked_path}',
            )
        # Leadership retains aggregate views & audit logs
        self.assertEqual(self.client.get('/dashboard/dept/leadership/revenue/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/dashboard/dept/leadership/funnel-leakage/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/dashboard/audit-logs/?dept=leadership').status_code, status.HTTP_200_OK)
        # Leadership Member Timeline excludes confidential payments & support
        lead_tl = self.client.get(f'/dashboard/users/{paid_member.id}/timeline/').content.decode('utf-8')
        self.assertNotIn('pay_timeline_secret_99', lead_tl)
        self.assertNotIn('Confidential support issue #77', lead_tl)

        # 3. Community Admin timeline shows support, NEVER payment details
        comm_role = self.AdminRole.objects.get(slug='community-moderator')
        comm_user = User.objects.create_user(
            phone_number='9933000011',
            username='comm_tl_test',
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            department='community',
            admin_role=comm_role,
        )
        self.client.force_login(comm_user)
        comm_tl = self.client.get(f'/dashboard/users/{paid_member.id}/timeline/').content.decode('utf-8')
        self.assertIn('Confidential support issue #77', comm_tl)
        self.assertNotIn('pay_timeline_secret_99', comm_tl)

        # 4. Pathway-scoped staff blocked from out-of-scope member timeline (403)
        scoped_comm = self._make_staff(
            'scoped_tl_staff',
            '9933000012',
            'community',
            ['users.view'],
            assigned_pathway=self.pathways[0],
        )
        self.client.force_login(scoped_comm)
        self.assertEqual(
            self.client.get(f'/dashboard/users/{paid_member.id}/timeline/').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/dashboard/users/{unactivated_payer.id}/timeline/').status_code,
            status.HTTP_403_FORBIDDEN,
        )


class SynentryPhase1FollowUpFixesTest(APITestCase):
    def setUp(self):
        call_command('seed_synentry')
        from app.models import AdminRole, Pathway, User

        self.AdminRole = AdminRole
        self.Pathway = Pathway
        self.User = User
        self.super_admin = User.objects.get(username='synentry_admin')
        self.pathways = list(Pathway.objects.order_by('order'))

    def _make_staff(self, username, phone, dept, perms, assigned_pathway=None):
        role = self.AdminRole.objects.create(
            name=f'Role {username}',
            slug=f'role-{username}',
            department=dept,
            role_type='department_staff',
            permissions=perms,
            is_active=True,
        )
        return self.User.objects.create_user(
            phone_number=phone,
            username=username,
            full_name=username,
            password='DeptPassword@123',
            is_staff=True,
            is_superuser=False,
            is_phone_verified=True,
            is_profile_completed=True,
            department=dept,
            admin_role=role,
            assigned_pathway=assigned_pathway,
        )

    def test_community_followups_exact_kpis_over_100_filters_search_and_pathway_isolation(self):
        from django.utils import timezone
        from app.models import JourneyMonth, StudySession, SupportTicket, User, UserSessionProgress

        p1, p2 = self.pathways[0], self.pathways[1]
        month = JourneyMonth.objects.first()
        session = StudySession.objects.filter(journey_month=month).first()

        # Record baseline seeded paid members before bulk-creating 116 new paid members
        baseline_paid_all = User.objects.filter(is_member=True).count()
        baseline_paid_p1 = User.objects.filter(is_member=True, selected_pathway=p1).count()

        # Bulk-create 105 paid members in Pathway 1 (unassessed, no learning) + 10 in Pathway 2
        now = timezone.now()
        bulk_users = []
        for i in range(105):
            bulk_users.append(
                User(
                    phone_number=f'951000{i:04d}',
                    full_name=f'P1 Member {i:03d}',
                    is_phone_verified=True,
                    is_profile_completed=True,
                    is_member=True,
                    membership_activated_at=now,
                    career_pass_id=f'CP-P1-{i:04d}',
                    selected_pathway=p1,
                    is_assessment_completed=False,
                )
            )
        for i in range(10):
            bulk_users.append(
                User(
                    phone_number=f'952000{i:04d}',
                    full_name=f'P2 SecretMember {i:03d}',
                    is_phone_verified=True,
                    is_profile_completed=True,
                    is_member=True,
                    membership_activated_at=now,
                    career_pass_id=f'CP-P2-{i:04d}',
                    selected_pathway=p2,
                    is_assessment_completed=False,
                )
            )
        User.objects.bulk_create(bulk_users)

        # Create 1 assessed + learning-active member in P1 with an open support ticket (only open_support signal)
        ticket_only_member = User.objects.create_user(
            phone_number='9519990001',
            full_name='TicketOnly Alice',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=True,
            membership_activated_at=now,
            career_pass_id='CP-ALICE-01',
            selected_pathway=p1,
            is_assessment_completed=True,
        )
        UserSessionProgress.objects.create(
            user=ticket_only_member,
            session=session,
            status='completed',
            progress_percent=100,
            completed_at=now,
        )
        SupportTicket.objects.create(
            user=ticket_only_member,
            subject='Alice Open Ticket',
            message='Need help',
            status='open',
        )

        # 1. Super Admin sees exact totals across ALL paid at-risk members (baseline + 116 new),
        #    while displayed table rows are capped at 100.
        self.client.force_login(self.super_admin)
        resp_all = self.client.get('/dashboard/dept/community/follow-ups/')
        self.assertEqual(resp_all.status_code, status.HTTP_200_OK)
        kpis_by_label = {k['label']: k['value'] for k in resp_all.context['kpis']}
        self.assertEqual(kpis_by_label['At-Risk Members in Queue'], baseline_paid_all + 116)
        self.assertGreaterEqual(kpis_by_label['Pending Assessment'], 115)
        self.assertGreaterEqual(kpis_by_label['Zero Learning Activity'], 115)
        self.assertGreaterEqual(kpis_by_label['Open Support Questions'], 1)
        self.assertEqual(len(resp_all.context['rows']), 100)

        # 2. Signal filter: open_support includes Alice
        resp_open = self.client.get('/dashboard/dept/community/follow-ups/?signal=open_support&q=TicketOnly+Alice')
        self.assertEqual(resp_open.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_open.context['rows']), 1)
        self.assertIn('TicketOnly Alice', resp_open.context['rows'][0][0])

        # 3. Search filter: q=P1 Member 042 returns exact matching member
        resp_search = self.client.get('/dashboard/dept/community/follow-ups/?signal=not_assessed&q=P1+Member+042')
        self.assertEqual(resp_search.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_search.context['rows']), 1)
        self.assertIn('P1 Member 042', resp_search.context['rows'][0][0])

        # 4. Pathway-scoped Community Staff (Pathway 1) sees exact P1 totals (baseline_p1 + 106),
        #    and searching for Pathway 2 member returns 0 rows.
        p1_comm = self._make_staff(
            'p1_comm_fu',
            '9519990009',
            'community',
            ['community.view', 'users.view'],
            assigned_pathway=p1,
        )
        self.client.force_login(p1_comm)
        resp_p1 = self.client.get('/dashboard/dept/community/follow-ups/')
        self.assertEqual(resp_p1.status_code, status.HTTP_200_OK)
        p1_kpis = {k['label']: k['value'] for k in resp_p1.context['kpis']}
        self.assertEqual(p1_kpis['At-Risk Members in Queue'], baseline_paid_p1 + 106)
        self.assertGreaterEqual(p1_kpis['Pending Assessment'], 105)
        self.assertGreaterEqual(p1_kpis['Zero Learning Activity'], 105)
        self.assertGreaterEqual(p1_kpis['Open Support Questions'], 1)
        self.assertEqual(len(resp_p1.context['rows']), 100)

        resp_p1_leak = self.client.get('/dashboard/dept/community/follow-ups/?q=P2+SecretMember')
        self.assertEqual(resp_p1_leak.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_p1_leak.context['rows']), 0)

    def test_finance_reconciliation_exact_counts_over_50_per_bucket(self):
        from django.utils import timezone
        from app.models import MembershipPayment, MembershipPlan, User

        plan = MembershipPlan.objects.first()
        now = timezone.now()
        baseline_active_no_txn = User.objects.filter(is_member=True).exclude(
            id__in=MembershipPayment.objects.filter(status='paid').values_list('user_id', flat=True)
        ).count()

        # Bucket 1: 55 paid transactions where user.is_member=False
        inactive_users = [
            User(phone_number=f'961000{i:04d}', full_name=f'Unact {i}', is_member=False)
            for i in range(55)
        ]
        User.objects.bulk_create(inactive_users)
        inactive_ids = list(User.objects.filter(phone_number__startswith='961000').values_list('id', flat=True))
        MembershipPayment.objects.bulk_create(
            [
                MembershipPayment(
                    user_id=uid,
                    plan=plan,
                    amount=340,
                    status='paid',
                    razorpay_order_id=f'ord_unact_{idx}',
                    razorpay_payment_id=f'pay_unact_{idx}',
                    paid_at=now,
                )
                for idx, uid in enumerate(inactive_ids)
            ]
        )

        # Bucket 2: 53 active members with NO paid transaction
        User.objects.bulk_create(
            [
                User(
                    phone_number=f'962000{i:04d}',
                    full_name=f'NoTxn {i}',
                    is_member=True,
                    membership_activated_at=now,
                )
                for i in range(53)
            ]
        )

        # Bucket 3: 54 failed/cancelled/created transactions
        MembershipPayment.objects.bulk_create(
            [
                MembershipPayment(
                    user_id=inactive_ids[0],
                    plan=plan,
                    amount=340,
                    status=('failed' if i % 3 == 0 else ('cancelled' if i % 3 == 1 else 'created')),
                    razorpay_order_id=f'ord_exc_{i}',
                )
                for i in range(54)
            ]
        )

        fin_staff = self._make_staff('fin_recon_50', '9699990001', 'finance', ['payments.view'])
        self.client.force_login(fin_staff)
        resp = self.client.get('/dashboard/dept/finance/reconciliation/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        kpis = {k['label']: k['value'] for k in resp.context['kpis']}
        self.assertEqual(kpis['Paid But Not Activated'], 55)
        self.assertEqual(kpis['Active Without Paid Txn'], baseline_active_no_txn + 53)
        self.assertEqual(kpis['Pending / Failed / Cancelled'], 54)
        # Displayed rows capped at 50 per bucket -> 150 total rows
        self.assertEqual(len(resp.context['rows']), 150)

    def test_finance_timeline_payment_only_and_learning_explicit_permissions(self):
        from django.utils import timezone
        from app.models import (
            CommunityPost,
            JourneyMonth,
            JourneyTask,
            MembershipPayment,
            MembershipPlan,
            StudySession,
            SupportTicket,
            User,
            UserAssessmentSubmission,
            UserSessionProgress,
            UserTaskProgress,
        )

        p1, p2 = self.pathways[0], self.pathways[1]
        plan = MembershipPlan.objects.first()
        month = JourneyMonth.objects.first()
        session = StudySession.objects.filter(journey_month=month).first()
        task = JourneyTask.objects.filter(journey_month=month).first()
        now = timezone.now()

        member = User.objects.create_user(
            phone_number='9711000001',
            full_name='Timeline Full Member',
            is_phone_verified=True,
            is_profile_completed=True,
            is_member=True,
            membership_activated_at=now,
            career_pass_id='CP-TL-9001',
            selected_pathway=p1,
            is_assessment_completed=True,
        )
        other_member = User.objects.create_user(
            phone_number='9711000002',
            full_name='Other Pathway Member',
            is_member=True,
            selected_pathway=p2,
        )
        MembershipPayment.objects.create(
            user=member,
            plan=plan,
            amount=340,
            status='paid',
            razorpay_order_id='ord_fin_tl_1',
            razorpay_payment_id='pay_fin_tl_secret_1',
            payment_method='upi',
            paid_at=now,
        )
        UserAssessmentSubmission.objects.create(
            user=member,
            pathway=p1,
            status='completed',
            readiness_score=88,
            completed_at=now,
        )
        UserSessionProgress.objects.create(
            user=member,
            session=session,
            status='completed',
            progress_percent=100,
            completed_at=now,
        )
        UserTaskProgress.objects.create(
            user=member,
            task=task,
            is_completed=True,
            completed_at=now,
        )
        CommunityPost.objects.create(author=member, content='Member secret post body', is_active=True)
        SupportTicket.objects.create(user=member, subject='Private Support Ticket 88', message='Help', status='open')

        # 1. Finance staff WITH payments.view (and NO users.view) -> allowed payment-only timeline
        fin_pay = self._make_staff('fin_tl_ok', '9711000010', 'finance', ['payments.view'])
        self.client.force_login(fin_pay)
        # Still blocked from general /dashboard/users/
        self.assertEqual(self.client.get('/dashboard/users/').status_code, status.HTTP_403_FORBIDDEN)
        fin_resp = self.client.get(f'/dashboard/users/{member.id}/timeline/')
        self.assertEqual(fin_resp.status_code, status.HTTP_200_OK)
        fin_html = fin_resp.content.decode('utf-8')
        # Sees payment event ONLY
        self.assertIn('pay_fin_tl_secret_1', fin_html)
        self.assertTrue(fin_resp.context['is_finance_only_timeline'])
        categories = {ev['category'] for ev in fin_resp.context['timeline_events']}
        self.assertEqual(categories, {'Payment'})
        # Does NOT expose unrelated events or profile/pathway/XP
        for forbidden_text in [
            'Account Created',
            'Career Pass Activated',
            'Initial Assessment',
            f'Completed Session: {session.title}',
            f'Completed Task: {task.title}',
            'Member secret post body',
            'Private Support Ticket 88',
            'Level &amp; XP',
        ]:
            self.assertNotIn(forbidden_text, fin_html)

        # 2. Finance staff WITHOUT payments.view -> 403 Forbidden
        fin_no_pay = self._make_staff('fin_tl_nopay', '9711000011', 'finance', ['overview.view'])
        self.client.force_login(fin_no_pay)
        self.assertEqual(
            self.client.get(f'/dashboard/users/{member.id}/timeline/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 3. Finance staff scoped to Pathway 1 blocked from Pathway 2 member timeline -> 403
        fin_scoped = self._make_staff('fin_tl_p1', '9711000012', 'finance', ['payments.view'], assigned_pathway=p1)
        self.client.force_login(fin_scoped)
        self.assertEqual(
            self.client.get(f'/dashboard/users/{other_member.id}/timeline/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 4. Community staff with ONLY users.view (no journey.view, no assessments.view) sees NEITHER learning NOR assessment events
        comm_users_only = self._make_staff('comm_users_only', '9711000013', 'community', ['users.view'])
        self.client.force_login(comm_users_only)
        comm_resp = self.client.get(f'/dashboard/users/{member.id}/timeline/')
        self.assertEqual(comm_resp.status_code, status.HTTP_200_OK)
        comm_cats = {ev['category'] for ev in comm_resp.context['timeline_events']}
        self.assertNotIn('Learning', comm_cats)
        self.assertNotIn('Assessment', comm_cats)
        self.assertNotIn('Payment', comm_cats)
        self.assertNotIn('Support', comm_cats)

        # 5. Granting journey.view ONLY reveals Learning (not Assessment); granting assessments.view ONLY reveals Assessment (not Learning)
        comm_journey = self._make_staff('comm_j_only', '9711000014', 'community', ['users.view', 'journey.view'])
        self.client.force_login(comm_journey)
        j_cats = {ev['category'] for ev in self.client.get(f'/dashboard/users/{member.id}/timeline/').context['timeline_events']}
        self.assertIn('Learning', j_cats)
        self.assertNotIn('Assessment', j_cats)

        adm_assess = self._make_staff('adm_a_only', '9711000015', 'admissions', ['users.view', 'assessments.view'])
        self.client.force_login(adm_assess)
        a_cats = {ev['category'] for ev in self.client.get(f'/dashboard/users/{member.id}/timeline/').context['timeline_events']}
        self.assertIn('Assessment', a_cats)
        self.assertNotIn('Learning', a_cats)

        # 6. Super Admin sees ALL event categories
        self.client.force_login(self.super_admin)
        su_cats = {ev['category'] for ev in self.client.get(f'/dashboard/users/{member.id}/timeline/').context['timeline_events']}
        self.assertTrue({'Acquisition', 'Membership', 'Payment', 'Assessment', 'Learning', 'Community', 'Support'}.issubset(su_cats))

    def test_department_overview_pathway_isolation_and_academic_shared_curriculum(self):
        import json
        from django.utils import timezone
        from app.models import (
            JourneyMonth,
            JourneyTask,
            MembershipPayment,
            MembershipPlan,
            StudySession,
            User,
            UserSessionProgress,
            UserTaskProgress,
        )

        p1, p2 = self.pathways[0], self.pathways[1]
        plan = MembershipPlan.objects.first()
        now = timezone.now()

        # Clear existing curriculum to verify exact counts for shared vs P1 vs P2
        JourneyMonth.objects.all().delete()
        shared_m = JourneyMonth.objects.create(pathway=None, month_number=1, title='Shared Orientation', is_active=True)
        p1_m = JourneyMonth.objects.create(pathway=p1, month_number=2, title='P1 Core', is_active=True)
        p2_m = JourneyMonth.objects.create(pathway=p2, month_number=3, title='P2 Core', is_active=True)

        shared_s = StudySession.objects.create(journey_month=shared_m, session_number=1, title='Shared Sess', duration_minutes=15, xp_reward=10)
        p1_s = StudySession.objects.create(journey_month=p1_m, session_number=1, title='P1 Sess', duration_minutes=20, xp_reward=10)
        p2_s = StudySession.objects.create(journey_month=p2_m, session_number=1, title='P2 Sess', duration_minutes=20, xp_reward=10)

        shared_t = JourneyTask.objects.create(journey_month=shared_m, order=1, title='Shared Task', xp_reward=10)
        p1_t = JourneyTask.objects.create(journey_month=p1_m, order=1, title='P1 Task', xp_reward=10)
        p2_t = JourneyTask.objects.create(journey_month=p2_m, order=1, title='P2 Task', xp_reward=10)

        u1 = User.objects.create_user(
            phone_number='9811000001', full_name='P1 Learner', is_phone_verified=True,
            is_profile_completed=True, is_member=True, selected_pathway=p1,
        )
        u2 = User.objects.create_user(
            phone_number='9811000002', full_name='P2 Learner', is_phone_verified=True,
            is_profile_completed=True, is_member=True, selected_pathway=p2,
        )
        MembershipPayment.objects.create(user=u1, plan=plan, amount=340, status='paid', razorpay_order_id='ord_iso_1', paid_at=now)
        MembershipPayment.objects.create(user=u2, plan=plan, amount=340, status='paid', razorpay_order_id='ord_iso_2', paid_at=now)
        UserSessionProgress.objects.create(user=u1, session=p1_s, status='completed', progress_percent=100, completed_at=now)
        UserSessionProgress.objects.create(user=u2, session=p2_s, status='completed', progress_percent=100, completed_at=now)
        UserTaskProgress.objects.create(user=u1, task=p1_t, is_completed=True, completed_at=now)
        UserTaskProgress.objects.create(user=u2, task=p2_t, is_completed=True, completed_at=now)

        # 1. Growth overview scoped to P1: Checkout Starts == 1, chart pathway labels only [p1.title]
        growth_p1 = self._make_staff('growth_p1_iso', '9811000010', 'growth', ['overview.view'], assigned_pathway=p1)
        self.client.force_login(growth_p1)
        g_resp = self.client.get('/dashboard/dept/growth/')
        self.assertEqual(g_resp.status_code, status.HTTP_200_OK)
        g_kpis = {k['label']: k['value'] for k in g_resp.context['dept_kpis']}
        self.assertEqual(g_kpis['Checkout Starts'], 1)
        self.assertEqual(g_kpis['Paid Admissions'], 1)
        self.assertEqual(json.loads(g_resp.context['pathway_labels_json']), [p1.title])

        # 2. Community overview scoped to P1: Session Completions == 1, Task Completions == 1
        comm_p1 = self._make_staff('comm_p1_iso', '9811000011', 'community', ['overview.view'], assigned_pathway=p1)
        self.client.force_login(comm_p1)
        c_resp = self.client.get('/dashboard/dept/community/')
        self.assertEqual(c_resp.status_code, status.HTTP_200_OK)
        c_kpis = {k['label']: k['value'] for k in c_resp.context['dept_kpis']}
        self.assertEqual(c_kpis['Session Completions'], 1)
        self.assertEqual(c_kpis['Task Completions'], 1)

        # 3. Academic overview scoped to P1: includes shared + P1 (2 modules, 2 sessions, 2 tasks), excludes P2
        acad_p1 = self._make_staff('acad_p1_iso', '9811000012', 'academic', ['overview.view'], assigned_pathway=p1)
        self.client.force_login(acad_p1)
        a_resp = self.client.get('/dashboard/dept/academic/')
        self.assertEqual(a_resp.status_code, status.HTTP_200_OK)
        a_kpis = {k['label']: k['value'] for k in a_resp.context['dept_kpis']}
        self.assertEqual(a_kpis['Configured Pathways'], 1)
        self.assertEqual(a_kpis['Monthly Modules'], 2)
        self.assertEqual(a_kpis['Study Sessions'], 2)
        self.assertEqual(a_kpis['Learning Tasks'], 2)

        # 4. Super Admin sees all 3 modules, 3 sessions, 3 tasks, and both checkout starts
        self.client.force_login(self.super_admin)
        su_a = {k['label']: k['value'] for k in self.client.get('/dashboard/dept/academic/').context['dept_kpis']}
        self.assertEqual(su_a['Monthly Modules'], 3)
        self.assertEqual(su_a['Study Sessions'], 3)
        self.assertEqual(su_a['Learning Tasks'], 3)
        su_g = {k['label']: k['value'] for k in self.client.get('/dashboard/dept/growth/').context['dept_kpis']}
        self.assertEqual(su_g['Checkout Starts'], 2)

    def test_leadership_hygiene_aggregates_exports_and_mobile_api_compatibility(self):
        from app.models import AuditLog

        # 1. Leadership staff with ONLY overview.view (no payments.view, no support.view) accesses aggregate revenue & risks
        lead_min = self._make_staff('lead_min_hygiene', '9822000001', 'leadership', ['overview.view'])
        self.client.force_login(lead_min)
        self.assertEqual(self.client.get('/dashboard/dept/leadership/revenue/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/dashboard/dept/leadership/risks/').status_code, status.HTTP_200_OK)
        # Raw individual payment & support remain 403
        for blocked in (
            '/dashboard/payments/',
            '/dashboard/payments/export/',
            '/dashboard/support/',
            '/admin/app/membershippayment/',
            '/admin/app/supportticket/',
        ):
            self.assertEqual(self.client.get(blocked).status_code, status.HTTP_403_FORBIDDEN)

        # 2. Existing CSV export & audit logging remain unaffected for Super Admin
        self.client.force_login(self.super_admin)
        exp_resp = self.client.get('/dashboard/users/export/')
        self.assertEqual(exp_resp.status_code, status.HTTP_200_OK)
        self.assertIn('text/csv', exp_resp['Content-Type'])
        self.assertTrue(AuditLog.objects.filter(action='export.users_csv').exists())

        # 3. Existing mobile API endpoints remain unaffected
        self.client.logout()
        health_resp = self.client.get('/')
        self.assertEqual(health_resp.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=self.super_admin)
        pathways_resp = self.client.get('/api/pathways/')
        self.assertEqual(pathways_resp.status_code, status.HTTP_200_OK)

    def test_super_admin_sidebar_focused_pages_vs_department_cards_navigation(self):
        from app.models import MembershipPayment, MembershipPlan, SupportTicket, User

        plan = MembershipPlan.objects.first()
        sample_user = User.objects.create_user(phone_number='9844000001', full_name='Nav Sample Member', is_member=True)
        MembershipPayment.objects.create(
            user=sample_user,
            plan=plan,
            amount=340,
            status='paid',
            razorpay_order_id='ord_nav_secret_999',
            razorpay_payment_id='pay_nav_secret_999',
        )
        SupportTicket.objects.create(
            user=sample_user,
            subject='Nav Private Ticket 999',
            message='Secret details',
            status='open',
        )

        self.client.force_login(self.super_admin)

        # 1. Super Admin Home has all 6 department cards linking to complete /dashboard/dept/<slug>/ dashboards
        home_resp = self.client.get('/dashboard/')
        self.assertEqual(home_resp.status_code, status.HTTP_200_OK)
        home_html = home_resp.content.decode('utf-8')
        self.assertIn('theme-super-admin', home_html)
        for dept_slug in ('growth', 'community', 'finance', 'academic', 'admissions', 'leadership'):
            self.assertIn(f'/dashboard/dept/{dept_slug}/', home_html)

        # 2. Clicking a department card opens the COMPLETE department dashboard (dept theme + Back to Super Admin Dashboard)
        dept_resp = self.client.get('/dashboard/dept/finance/')
        self.assertEqual(dept_resp.status_code, status.HTTP_200_OK)
        dept_html = dept_resp.content.decode('utf-8')
        self.assertIn('theme-finance', dept_html)
        self.assertEqual(dept_resp.context['current_dept'], 'finance')
        self.assertIn('Back to Super Admin Dashboard', dept_html)

        # 3. Clicking any Super Admin sidebar focused section stays in Super Admin theme & sidebar (current_dept == '')
        for slug in ('pathways', 'growth', 'community', 'academic', 'admissions', 'leadership', 'settings'):
            sec_resp = self.client.get(f'/dashboard/super-admin/section/{slug}/')
            self.assertEqual(sec_resp.status_code, status.HTTP_200_OK, msg=f'Failed section {slug}')
            sec_html = sec_resp.content.decode('utf-8')
            self.assertIn('theme-super-admin', sec_html)
            self.assertEqual(sec_resp.context['current_dept'], '')
            self.assertNotIn('Back to Super Admin Dashboard', sec_html)
            if slug == 'leadership':
                # Aggregate-only: must not expose raw individual payment or support records
                self.assertNotIn('pay_nav_secret_999', sec_html)
                self.assertNotIn('Nav Private Ticket 999', sec_html)

        # 4. Reused sidebar pages (/dashboard/users/, /dashboard/payments/, /dashboard/roles/, /dashboard/audit-logs/)
        #    also stay in Super Admin theme & omit Back to Super Admin Dashboard (shown only inside department dashboards)
        for reused_url in ('/dashboard/users/', '/dashboard/payments/', '/dashboard/roles/', '/dashboard/audit-logs/'):
            r = self.client.get(reused_url)
            self.assertEqual(r.status_code, status.HTTP_200_OK)
            r_html = r.content.decode('utf-8')
            self.assertIn('theme-super-admin', r_html)
            self.assertNotIn('Back to Super Admin Dashboard', r_html)

        # 5. Department staff are strictly blocked (403) from all Super Admin focused sections
        dept_staff = self._make_staff('nav_dept_staff', '9844000010', 'growth', ['overview.view', 'users.view'])
        self.client.force_login(dept_staff)
        for slug in ('pathways', 'growth', 'community', 'academic', 'admissions', 'leadership', 'settings'):
            self.assertEqual(
                self.client.get(f'/dashboard/super-admin/section/{slug}/').status_code,
                status.HTTP_403_FORBIDDEN,
            )

    def test_six_department_dashboards_distinct_themes_headings_and_super_admin_unchanged(self):
        self.client.force_login(self.super_admin)

        # Super Admin dashboard strictly preserved
        sa_resp = self.client.get('/dashboard/')
        self.assertEqual(sa_resp.status_code, status.HTTP_200_OK)
        sa_html = sa_resp.content.decode('utf-8')
        self.assertIn('theme-super-admin', sa_html)
        self.assertIn('Welcome back, Super Admin', sa_html)

        expected_depts = [
            ('growth', 'theme-growth', 'Welcome to Growth &amp; Acquisition', 'Acquisition &amp; Conversion Funnel'),
            ('community', 'theme-community', 'Welcome to Community Operations', 'Active Members by Pathway'),
            ('finance', 'theme-finance', 'Welcome to Payments &amp; Finance', 'Month-Wise Payment Summary'),
            ('academic', 'theme-academic', 'Welcome to Academic &amp; Pathway', 'Learners Across Pathways'),
            ('admissions', 'theme-admissions', 'Welcome to Entrance &amp; Admissions', 'Eligible Candidates by Pathway'),
            ('leadership', 'theme-leadership', 'Welcome to Leadership Dashboard', 'Platform Conversion &amp; Leakage Funnel'),
        ]
        for slug, theme_cls, heading, expected_section in expected_depts:
            resp = self.client.get(f'/dashboard/dept/{slug}/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK, msg=f'Failed {slug}')
            html = resp.content.decode('utf-8')
            self.assertIn(f'class="{theme_cls}"', html)
            self.assertIn(heading, html)
            self.assertNotIn('Welcome back, Admin', html)
            self.assertIn(expected_section, html)
            # Every department dashboard uses 6 distinct KPI colour classes
            kpi_classes = {k['cls'] for k in resp.context['dept_kpis']}
            self.assertEqual(len(kpi_classes), 6, msg=f'{slug} KPI cards should use 6 distinct palette slots')


class SynentryUnifiedLoginAndSessionSecurityTest(APITestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        call_command('seed_synentry')
        from app.models import AdminRole, Pathway, User

        self.AdminRole = AdminRole
        self.Pathway = Pathway
        self.User = User
        self.super_admin = User.objects.get(username='synentry_admin')
        self.pathways = list(Pathway.objects.order_by('order'))

    def tearDown(self):
        from django.core.cache import cache

        cache.clear()

    def test_unified_login_page_blank_fields_invalid_credentials_and_throttling(self):
        from app.models import AuditLog

        # 1. Public login page renders with blank fields and NO username hint
        get_resp = self.client.get('/dashboard/login/')
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        html = get_resp.content.decode('utf-8')
        self.assertNotIn('synentry_admin', html)
        self.assertIn('value=""', html)

        # 2. Blank fields rejected with 400
        blank_resp = self.client.post('/dashboard/login/', {'username': '', 'password': ''})
        self.assertEqual(blank_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Invalid credentials return identical generic error for existing vs nonexistent usernames
        bad_existing = self.client.post(
            '/dashboard/login/',
            {'username': 'synentry_admin', 'password': 'WrongPassword#123'},
        )
        bad_nonexistent = self.client.post(
            '/dashboard/login/',
            {'username': 'no_such_user_xyz', 'password': 'WrongPassword#123'},
        )
        self.assertEqual(bad_existing.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(bad_nonexistent.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn('Invalid credentials or account inactive.', bad_existing.content.decode('utf-8'))
        self.assertIn('Invalid credentials or account inactive.', bad_nonexistent.content.decode('utf-8'))

        # 4. Login throttling triggers HTTP 429 after 5 failed attempts and never logs passwords
        for _ in range(4):
            self.client.post(
                '/dashboard/login/',
                {'username': 'synentry_admin', 'password': 'WrongPassword#123'},
            )
        throttled = self.client.post(
            '/dashboard/login/',
            {'username': 'synentry_admin', 'password': 'WrongPassword#123'},
        )
        self.assertEqual(throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertTrue(AuditLog.objects.filter(action='admin.login_throttled').exists())
        for log in AuditLog.objects.filter(action__in=('admin.login_failed', 'admin.login_throttled')):
            self.assertNotIn('WrongPassword#123', str(log.changes))
            self.assertNotIn('WrongPassword#123', log.summary)

    def test_provision_department_admins_first_login_password_change_isolation_and_expiry(self):
        import io
        import time
        from unittest.mock import patch
        from app.models import AuditLog, User

        env_passwords = {
            'GROWTH_ADMIN_INITIAL_PASSWORD': 'TempGrowth#Pass91',
            'COMMUNITY_ADMIN_INITIAL_PASSWORD': 'TempComm#Pass92',
            'FINANCE_ADMIN_INITIAL_PASSWORD': 'TempFin#Pass93',
            'ACADEMIC_ADMIN_INITIAL_PASSWORD': 'TempAcad#Pass94',
            'ADMISSIONS_ADMIN_INITIAL_PASSWORD': 'TempAdm#Pass95',
            'LEADERSHIP_ADMIN_INITIAL_PASSWORD': 'TempLead#Pass96',
        }
        orig_su_hash = self.super_admin.password

        # 1. Provision all 6 department accounts via env vars (never prints passwords, never touches Super Admin)
        out = io.StringIO()
        with patch.dict('os.environ', env_passwords, clear=False):
            call_command('provision_department_admins', stdout=out)
        output_text = out.getvalue()
        for pwd in env_passwords.values():
            self.assertNotIn(pwd, output_text)

        self.super_admin.refresh_from_db()
        self.assertEqual(self.super_admin.password, orig_su_hash)

        # 2. Verify custom_permissions safety: must_change_password is never treated as a permission
        growth_user = User.objects.get(username='growth_admin')
        self.assertTrue(growth_user.must_change_password)
        self.assertNotIn('must_change_password', growth_user.get_admin_permissions())
        # Preserves existing grant/revoke keys
        growth_user.custom_permissions = {'grant': ['users.export'], 'must_change_password': True}
        growth_user.save(update_fields=['custom_permissions'])
        growth_user.set_must_change_password(True)
        self.assertIn('users.export', growth_user.get_admin_permissions())
        # Refuses to overwrite unexpected non-dict JSON
        growth_user.custom_permissions = ['unexpected_list']
        with self.assertRaises(ValueError):
            growth_user.set_must_change_password(True, save=False)
        growth_user.refresh_from_db()

        # 3. Rerunning provisioning skips existing accounts and never resets passwords
        out2 = io.StringIO()
        with patch.dict('os.environ', {'GROWTH_ADMIN_INITIAL_PASSWORD': 'Different#Reset99'}, clear=False):
            call_command('provision_department_admins', stdout=out2)
        self.assertIn('SKIPPED', out2.getvalue())
        growth_user.refresh_from_db()
        self.assertTrue(growth_user.check_password('TempGrowth#Pass91'))

        # 4. Login with temporary password enforces first-login password change across BOTH /dashboard/ and /admin/
        login_resp = self.client.post(
            '/dashboard/login/',
            {'username': 'growth_admin', 'password': 'TempGrowth#Pass91'},
        )
        self.assertEqual(login_resp.status_code, status.HTTP_302_FOUND)
        self.assertEqual(login_resp['Location'], '/dashboard/change-password/')

        # Blocked from dashboard AND Django Admin until password changed
        for blocked_before_change in ('/dashboard/dept/growth/', '/dashboard/', '/admin/', '/admin/app/user/'):
            r = self.client.get(blocked_before_change)
            self.assertEqual(r.status_code, status.HTTP_302_FOUND, msg=f'Should redirect {blocked_before_change}')
            self.assertEqual(r['Location'], '/dashboard/change-password/')

        # Complete password change -> clears flag and redirects to Growth dashboard ONLY
        change_resp = self.client.post(
            '/dashboard/change-password/',
            {
                'current_password': 'TempGrowth#Pass91',
                'new_password': 'NewStrongGrowth#2026!',
                'confirm_password': 'NewStrongGrowth#2026!',
            },
        )
        self.assertEqual(change_resp.status_code, status.HTTP_302_FOUND)
        self.assertIn('/dashboard/dept/growth/', change_resp['Location'])
        growth_user.refresh_from_db()
        self.assertFalse(growth_user.must_change_password)
        self.assertTrue(growth_user.check_password('NewStrongGrowth#2026!'))
        self.assertTrue(AuditLog.objects.filter(action='admin.password_changed').exists())
        for log in AuditLog.objects.filter(action='admin.password_changed'):
            self.assertNotIn('NewStrongGrowth#2026!', str(log.changes))

        # 5. Strict cross-department isolation (403 on all other 5 departments + Super Admin Home)
        self.assertEqual(self.client.get('/dashboard/dept/growth/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/dashboard/').status_code, status.HTTP_403_FORBIDDEN)
        for other in ('community', 'finance', 'academic', 'admissions', 'leadership'):
            self.assertEqual(
                self.client.get(f'/dashboard/dept/{other}/').status_code,
                status.HTTP_403_FORBIDDEN,
            )

        # 6. Absolute session expiry invalidates session and redirects to /dashboard/login/
        session = self.client.session
        session['_admin_login_at'] = time.time() - (60 * 60 * 10)
        session.save()
        expired_resp = self.client.get('/dashboard/dept/growth/')
        self.assertEqual(expired_resp.status_code, status.HTTP_302_FOUND)
        self.assertIn('/dashboard/login/', expired_resp['Location'])

        # 7. Test all remaining 5 department accounts route strictly to their own department after password change
        dept_pairs = [
            ('community_admin', 'TempComm#Pass92', 'NewCommStrong#2026!', 'community'),
            ('finance_admin', 'TempFin#Pass93', 'NewFinStrong#2026!', 'finance'),
            ('academic_admin', 'TempAcad#Pass94', 'NewAcadStrong#2026!', 'academic'),
            ('admissions_admin', 'TempAdm#Pass95', 'NewAdmStrong#2026!', 'admissions'),
            ('leadership_admin', 'TempLead#Pass96', 'NewLeadStrong#2026!', 'leadership'),
        ]
        for uname, temp_pwd, new_pwd, dept_slug in dept_pairs:
            r1 = self.client.post('/dashboard/login/', {'username': uname, 'password': temp_pwd})
            self.assertEqual(r1.status_code, status.HTTP_302_FOUND)
            self.assertEqual(r1['Location'], '/dashboard/change-password/')
            r2 = self.client.post(
                '/dashboard/change-password/',
                {'current_password': temp_pwd, 'new_password': new_pwd, 'confirm_password': new_pwd},
            )
            self.assertEqual(r2.status_code, status.HTTP_302_FOUND)
            self.assertIn(f'/dashboard/dept/{dept_slug}/', r2['Location'])
            self.assertEqual(self.client.get(f'/dashboard/dept/{dept_slug}/').status_code, status.HTTP_200_OK)
            self.assertEqual(self.client.get('/dashboard/').status_code, status.HTTP_403_FORBIDDEN)
            self.client.get('/dashboard/logout/')

        # 8. Super Admin login routes to Super Admin Home and retains access to all 6 departments
        su_login = self.client.post(
            '/dashboard/login/',
            {'username': 'synentry_admin', 'password': 'admin@555'},
        )
        self.assertEqual(su_login.status_code, status.HTTP_302_FOUND)
        self.assertEqual(su_login['Location'], '/dashboard/')
        for dept_slug in ('growth', 'community', 'finance', 'academic', 'admissions', 'leadership'):
            self.assertEqual(self.client.get(f'/dashboard/dept/{dept_slug}/').status_code, status.HTTP_200_OK)

        # 9. Logout invalidates session & unauthenticated API access returns 401
        self.client.get('/dashboard/logout/')
        self.assertEqual(self.client.get('/dashboard/').status_code, status.HTTP_302_FOUND)
        self.assertEqual(self.client.get('/api/pathways/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_exact_department_credentials_sync_login_rejection_and_isolation(self):
        import io
        from unittest.mock import patch
        from django.core.cache import cache
        from app.models import User

        exact_env = {
            'GROWTH_ADMIN_INITIAL_PASSWORD': 'Growth@82Ad',
            'COMMUNITY_ADMIN_INITIAL_PASSWORD': 'Community@7C',
            'FINANCE_ADMIN_INITIAL_PASSWORD': 'Finance@6F',
            'ACADEMIC_ADMIN_INITIAL_PASSWORD': 'Academic@5A',
            'ADMISSIONS_ADMIN_INITIAL_PASSWORD': 'Admit@9S',
            'LEADERSHIP_ADMIN_INITIAL_PASSWORD': 'Leader@4L',
        }
        orig_su_hash = self.super_admin.password

        # 1. Provision all 6 with --no-force-password-change (direct dashboard login)
        out = io.StringIO()
        with patch.dict('os.environ', exact_env, clear=False):
            call_command('provision_department_admins', '--no-force-password-change', stdout=out)
        for pwd in exact_env.values():
            self.assertNotIn(pwd, out.getvalue())

        # Assign pathway scope & custom grant to growth_admin to verify --sync-passwords preserves them
        g_user = User.objects.get(username='growth_admin')
        g_user.assigned_pathway = self.pathways[0]
        g_user.custom_permissions = {'grant': ['users.export']}
        g_user.save(update_fields=['assigned_pathway', 'custom_permissions'])
        orig_role_id = g_user.admin_role_id

        # 2. Run --sync-passwords --no-force-password-change -> preserves role, permissions, status, pathway & Super Admin
        out_sync = io.StringIO()
        with patch.dict('os.environ', exact_env, clear=False):
            call_command('provision_department_admins', '--sync-passwords', '--no-force-password-change', stdout=out_sync)
        g_user.refresh_from_db()
        self.assertEqual(g_user.admin_role_id, orig_role_id)
        self.assertEqual(g_user.assigned_pathway_id, self.pathways[0].id)
        self.assertIn('users.export', g_user.get_admin_permissions())
        self.assertTrue(g_user.is_active)
        self.super_admin.refresh_from_db()
        self.assertEqual(self.super_admin.password, orig_su_hash)

        # 3. Verify all 6 exact credentials: hashed storage, wrong password rejected (401), correct password redirects & isolates (403)
        all_specs = [
            ('growth_admin', 'Growth@82Ad', 'growth'),
            ('community_admin', 'Community@7C', 'community'),
            ('finance_admin', 'Finance@6F', 'finance'),
            ('academic_admin', 'Academic@5A', 'academic'),
            ('admissions_admin', 'Admit@9S', 'admissions'),
            ('leadership_admin', 'Leader@4L', 'leadership'),
        ]
        all_depts = [d for _, _, d in all_specs]
        for uname, exact_pwd, dept_slug in all_specs:
            cache.clear()
            u = User.objects.get(username=uname)
            # Hashed in DB, never plain text
            self.assertTrue(u.password.startswith('pbkdf2_sha256$'))
            self.assertNotEqual(u.password, exact_pwd)

            # Wrong password rejected (401)
            bad = self.client.post('/dashboard/login/', {'username': uname, 'password': 'WrongPassword#000'})
            self.assertEqual(bad.status_code, status.HTTP_401_UNAUTHORIZED)

            # Exact password succeeds and redirects directly to assigned department
            ok = self.client.post('/dashboard/login/', {'username': uname, 'password': exact_pwd})
            self.assertEqual(ok.status_code, status.HTTP_302_FOUND)
            self.assertIn(f'/dashboard/dept/{dept_slug}/', ok['Location'])
            self.assertEqual(self.client.get(f'/dashboard/dept/{dept_slug}/').status_code, status.HTTP_200_OK)

            # Cross-department access blocked with 403
            for other in all_depts:
                if other != dept_slug:
                    self.assertEqual(
                        self.client.get(f'/dashboard/dept/{other}/').status_code,
                        status.HTTP_403_FORBIDDEN,
                        msg=f'{uname} unexpectedly accessed {other}',
                    )
            self.client.get('/dashboard/logout/')

        # 4. Super Admin login still works and accesses /dashboard/
        cache.clear()
        su_ok = self.client.post('/dashboard/login/', {'username': 'synentry_admin', 'password': 'admin@555'})
        self.assertEqual(su_ok.status_code, status.HTTP_302_FOUND)
        self.assertEqual(su_ok['Location'], '/dashboard/')




