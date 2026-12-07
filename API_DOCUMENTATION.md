# Synentry Complete API Documentation (Request Body & JSON Responses)

- **Live Base URL**: `https://synentry.pythonanywhere.com`
- **Local Base URL**: `http://127.0.0.1:8000`
- **Interactive Swagger UI**: `https://synentry.pythonanywhere.com/api/docs/`

## Common Headers
- **Public Endpoints**:
  ```http
  Content-Type: application/json
  ```
- **Protected Endpoints** (No `Bearer` needed — pass `token` directly in `Authorization` header; token **never expires** until `/api/auth/logout/` is called):
  ```http
  Authorization: 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
  Content-Type: application/json
  ```

---

## 1. Authentication & Onboarding (Screens 1–3)

### 1.1 Send OTP
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/auth/send-otp/`
- **Auth**: Public
- **Request Body**:
```json
{
  "country_code": "+91",
  "phone_number": "9876543210"
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "We've sent a 4-digit code to +91 9876543210.",
  "country_code": "+91",
  "phone_number": "9876543210",
  "formatted_phone": "+91 9876543210",
  "is_existing_user": false,
  "expires_in_seconds": 300,
  "resend_cooldown_seconds": 45,
  "demo_otp": "4829"
}
```

---

### 1.2 Resend OTP
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/auth/resend-otp/`
- **Auth**: Public
- **Request Body**:
```json
{
  "country_code": "+91",
  "phone_number": "9876543210"
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "A new 4-digit verification code was sent to +91 9876543210.",
  "country_code": "+91",
  "phone_number": "9876543210",
  "resend_cooldown_seconds": 45,
  "demo_otp": "7391"
}
```

---

### 1.3 Verify OTP & Get Permanent Token
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/auth/verify-otp/`
- **Auth**: Public
- **Request Body**:
```json
{
  "country_code": "+91",
  "phone_number": "9876543210",
  "otp": "4829"
}
```
*(Note: While `OTP_DEMO_MODE=True`, `"1234"` is also accepted).*
- **Response (`200 OK`)**:
```json
{
  "message": "Phone number verified successfully.",
  "is_new_user": true,
  "onboarding_step": "register_profile",
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "user": {
    "id": 7,
    "country_code": "+91",
    "phone_number": "9876543210",
    "formatted_phone": "+91 9876543210",
    "full_name": "",
    "first_name": "Explorer",
    "initials": "SY",
    "email": null,
    "date_of_birth": null,
    "place": "",
    "educational_qualification": "",
    "bio": "",
    "avatar": null,
    "avatar_url": null,
    "avatar_bg_color": "#7C3AED",
    "level": 1,
    "level_title": "Explorer",
    "level_badge": "Level 1 • Explorer",
    "xp_points": 0,
    "is_phone_verified": true,
    "is_profile_completed": false,
    "is_member": false,
    "career_pass_id": null,
    "membership_activated_at": null,
    "selected_pathway": null,
    "is_assessment_completed": false,
    "notifications_enabled": true,
    "onboarding_step": "register_profile",
    "created_at": "2026-12-02T14:00:00+05:30"
  }
}
```
*(`onboarding_step` values: `"register_profile"` -> `"membership_payment"` -> `"choose_pathway"` -> `"initial_assessment"` -> `"completed"`).*

---

### 1.4 Create Account (Register Profile — Screen 3)
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/auth/register/`
- **Header**: `Authorization: <token>` *(or pass `phone_number` directly in body)*
- **Request Body**:
```json
{
  "full_name": "Aryan Sharma",
  "date_of_birth": "15/08/2002",
  "place": "Kochi",
  "educational_qualification": "B.Tech in Computer Science",
  "email": "aryan@example.com"
}
```
*(`date_of_birth` accepts `"DD/MM/YYYY"`, `"DD-MM-YYYY"`, or `"YYYY-MM-DD"`; `email` is optional).*
- **Response (`200 OK`)**:
```json
{
  "message": "Account registered successfully.",
  "onboarding_step": "membership_payment",
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "user": {
    "id": 7,
    "country_code": "+91",
    "phone_number": "9876543210",
    "formatted_phone": "+91 9876543210",
    "full_name": "Aryan Sharma",
    "first_name": "Aryan",
    "initials": "AS",
    "email": "aryan@example.com",
    "date_of_birth": "2002-08-15",
    "place": "Kochi",
    "educational_qualification": "B.Tech in Computer Science",
    "bio": "",
    "avatar": null,
    "avatar_url": null,
    "avatar_bg_color": "#7C3AED",
    "level": 1,
    "level_title": "Explorer",
    "level_badge": "Level 1 • Explorer",
    "xp_points": 0,
    "is_phone_verified": true,
    "is_profile_completed": true,
    "is_member": false,
    "career_pass_id": null,
    "membership_activated_at": null,
    "selected_pathway": null,
    "is_assessment_completed": false,
    "notifications_enabled": true,
    "onboarding_step": "membership_payment",
    "created_at": "2026-12-02T14:00:00+05:30"
  }
}
```

---

### 1.5 Logout (Only Way Session Ends)
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/auth/logout/`
- **Header**: `Authorization: <token>`
- **Request Body**: `{}`
- **Response (`200 OK`)**:
```json
{
  "message": "Logged out successfully."
}
```

---

## 2. Membership & Razorpay ₹340 Payment (Screens 4–7)

### 2.1 Get Membership Plan & Status
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/membership/plan/`
- **Auth**: Bearer Token
- **Request Body**: None
- **Response (`200 OK`)**:
```json
{
  "plan": {
    "id": 1,
    "name": "Become a Member",
    "slug": "synentry-career-pass",
    "subtitle": "Unlock membership benefits by completing your registration.",
    "fee_inr": "340.00",
    "total_payable": "340.00",
    "currency": "INR",
    "benefits": [
      {
        "icon": "shield-check",
        "title": "Member account activation",
        "subtitle": "Activate your membership"
      },
      {
        "icon": "users",
        "title": "Access to member features",
        "subtitle": "Use features available to members"
      },
      {
        "icon": "headphones",
        "title": "Member support",
        "subtitle": "Get assistance with membership queries"
      },
      {
        "icon": "verified",
        "title": "Verified membership",
        "subtitle": "Membership status linked to your account"
      }
    ]
  },
  "is_member": false,
  "career_pass_id": null,
  "membership_activated_at": null,
  "last_payment": null,
  "supported_methods": ["upi", "card", "netbanking"],
  "upi_apps": ["GPay", "PhonePe", "Paytm"]
}
```

---

### 2.2 Create Razorpay Order (`Pay ₹340`)
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/membership/create-order/`
- **Auth**: Bearer Token
- **Request Body**: `{}`
- **Response (`201 Created`)**:
```json
{
  "order_id": "order_demo_a1b2c3d4e5f6",
  "amount": 340.0,
  "amount_paise": 34000,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_demo_key",
  "demo_mode": true,
  "merchant_name": "Synentry",
  "description": "Synentry Membership Fee",
  "prefill": {
    "name": "Aryan Sharma",
    "contact": "+919876543210",
    "email": "aryan@example.com"
  }
}
```

---

### 2.3 Verify Payment & Activate Membership
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/membership/verify-payment/`
- **Auth**: Bearer Token
- **Request Body**:
```json
{
  "razorpay_order_id": "order_demo_a1b2c3d4e5f6",
  "razorpay_payment_id": "pay_demo_9988776655",
  "razorpay_signature": "demo_verified_signature",
  "payment_method": "upi",
  "payment_method_detail": "GPay"
}
```
*(In Demo Mode, `razorpay_payment_id` and `razorpay_signature` are optional; `payment_method` can be `"upi"`, `"card"`, `"netbanking"`).*
- **Response (`200 OK`)**:
```json
{
  "message": "Membership activated successfully!",
  "onboarding_step": "choose_pathway",
  "payment": {
    "id": 1,
    "amount": "340.00",
    "currency": "INR",
    "razorpay_order_id": "order_demo_a1b2c3d4e5f6",
    "razorpay_payment_id": "pay_demo_9988776655",
    "payment_method": "upi",
    "payment_method_detail": "GPay",
    "status": "paid",
    "failure_reason": "",
    "paid_at": "2026-12-02T14:05:00+05:30",
    "created_at": "2026-12-02T14:04:30+05:30"
  },
  "user": {
    "id": 7,
    "full_name": "Aryan Sharma",
    "is_member": true,
    "career_pass_id": "SYN-2026-8F4C2A",
    "membership_activated_at": "2026-12-02T14:05:00+05:30",
    "onboarding_step": "choose_pathway"
  }
}
```

---

### 2.4 Cancel Payment (Screen 4 Red Banner)
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/membership/cancel-payment/`
- **Auth**: Bearer Token
- **Request Body**:
```json
{
  "razorpay_order_id": "order_demo_a1b2c3d4e5f6",
  "reason": "Payment cancelled. Please try again."
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "Payment cancelled. Please try again.",
  "payment": {
    "id": 1,
    "amount": "340.00",
    "currency": "INR",
    "razorpay_order_id": "order_demo_a1b2c3d4e5f6",
    "razorpay_payment_id": null,
    "payment_method": "",
    "payment_method_detail": "",
    "status": "cancelled",
    "failure_reason": "Payment cancelled. Please try again.",
    "paid_at": null,
    "created_at": "2026-12-02T14:04:30+05:30"
  }
}
```

---

### 2.5 Payment History
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/membership/history/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "amount": "340.00",
      "currency": "INR",
      "razorpay_order_id": "order_demo_a1b2c3d4e5f6",
      "razorpay_payment_id": "pay_demo_9988776655",
      "payment_method": "upi",
      "payment_method_detail": "GPay",
      "status": "paid",
      "failure_reason": "",
      "paid_at": "2026-12-02T14:05:00+05:30",
      "created_at": "2026-12-02T14:04:30+05:30"
    }
  ]
}
```

---

## 3. Pathways (Screen 8: Choose Your Pathway)

### 3.1 List Pathways
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/pathways/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "selected_pathway_id": null,
  "pathways": [
    {
      "id": 1,
      "title": "Career & Employment",
      "slug": "career-and-employment",
      "subtitle": "Build industry-ready skills.",
      "icon": "briefcase",
      "accent_color": "#7C3AED",
      "order": 1,
      "is_selected": false
    },
    {
      "id": 2,
      "title": "Business & Entrepreneurship",
      "slug": "business-and-entrepreneurship",
      "subtitle": "Start and grow your own venture.",
      "icon": "rocket",
      "accent_color": "#F59E0B",
      "order": 2,
      "is_selected": false
    },
    {
      "id": 3,
      "title": "Social Entrepreneurship",
      "slug": "social-entrepreneurship",
      "subtitle": "Create impact through people.",
      "icon": "leaf",
      "accent_color": "#10B981",
      "order": 3,
      "is_selected": false
    },
    {
      "id": 4,
      "title": "Freelancing & Independent Work",
      "slug": "freelancing-and-independent-work",
      "subtitle": "Gain real-world experience.",
      "icon": "laptop",
      "accent_color": "#0EA5E9",
      "order": 4,
      "is_selected": false
    }
  ]
}
```

---

### 3.2 Select Pathway
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/pathways/select/`
- **Auth**: Bearer Token
- **Request Body**:
```json
{
  "pathway_id": 1
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "Selected pathway: Career & Employment",
  "onboarding_step": "initial_assessment",
  "pathway": {
    "id": 1,
    "title": "Career & Employment",
    "slug": "career-and-employment",
    "subtitle": "Build industry-ready skills.",
    "icon": "briefcase",
    "accent_color": "#7C3AED",
    "order": 1,
    "is_selected": true
  }
}
```

---

## 4. Initial Assessment & Readiness Report (Screens 9–10)

### 4.1 Get Initial Assessment Questions (`Step 1 of 3`)
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/assessments/initial/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "submission_id": 1,
  "status": "in_progress",
  "current_step": 1,
  "total_steps": 3,
  "questions": [
    {
      "id": 1,
      "step_number": 1,
      "question_text": "Which situations best describes your approach to a new challenge?",
      "video_url": "https://cdn.synentry.example/videos/assessment-step-1.mp4",
      "video_thumbnail_url": "",
      "allow_multiple": true,
      "options": [
        { "id": 1, "option_text": "I seek a new project or topic", "order": 1 },
        { "id": 2, "option_text": "I enjoy guidance and clear steps", "order": 2 },
        { "id": 3, "option_text": "I try different solutions quickly", "order": 3 },
        { "id": 4, "option_text": "I prefer to watch how others do it", "order": 4 }
      ],
      "selected_option_ids": []
    }
  ]
}
```

---

### 4.2 Save Single Step Answer (`Next` Button)
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/assessments/answer/`
- **Auth**: Bearer Token
- **Request Body**:
```json
{
  "question_id": 1,
  "selected_option_ids": [1, 3]
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "Step 1 saved.",
  "submission_id": 1,
  "saved_step": 1,
  "next_step": 2,
  "total_steps": 3,
  "is_last_step": false
}
```

---

### 4.3 Submit Assessment & Generate Report
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/assessments/submit/`
- **Auth**: Bearer Token
- **Request Body**:
```json
{
  "answers": [
    { "question_id": 1, "selected_option_ids": [1, 3] },
    { "question_id": 2, "selected_option_ids": [5, 6] },
    { "question_id": 3, "selected_option_ids": [9, 10] }
  ]
}
```
*(Can also send `{}` if answers were already saved step-by-step via `/api/assessments/answer/`).*
- **Response (`200 OK`)**:
```json
{
  "message": "Assessment completed! Your readiness report is ready.",
  "onboarding_step": "completed",
  "report": {
    "id": 1,
    "status": "completed",
    "readiness_score": 82,
    "key_strengths": ["Problem Solving", "Communication", "Initiative"],
    "skill_gaps": ["Advanced Tools", "Industry Exposure", "Structured Planning"],
    "recommended_next_steps": ["Projects", "Practice", "Mentors"],
    "pathway_title": "Career & Employment",
    "completed_at": "2026-12-02T14:10:00+05:30"
  }
}
```

---

### 4.4 Get Assessment Report Summary (Screen 10)
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/assessments/report/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "id": 1,
  "status": "completed",
  "readiness_score": 82,
  "key_strengths": ["Problem Solving", "Communication"],
  "skill_gaps": ["Advanced Tools", "Industry Exposure"],
  "recommended_next_steps": ["Practice", "Projects", "Mentors"],
  "pathway_title": "Career & Employment",
  "completed_at": "2026-12-02T14:10:00+05:30"
}
```

---

### 4.5 Get Detailed Assessment Report (`See Detailed Report`)
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/assessments/report/detailed/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "id": 1,
  "status": "completed",
  "readiness_score": 82,
  "key_strengths": ["Problem Solving", "Communication"],
  "skill_gaps": ["Advanced Tools", "Industry Exposure"],
  "recommended_next_steps": ["Practice", "Projects", "Mentors"],
  "detailed_breakdown": {
    "category_scores": {
      "clarity_and_mindset": 86,
      "problem_solving": 82,
      "execution_readiness": 76,
      "industry_exposure": 70
    },
    "pathway_title": "Career & Employment",
    "question_responses": [
      {
        "step_number": 1,
        "question": "Which situations best describes your approach to a new challenge?",
        "selected_options": ["I seek a new project or topic", "I try different solutions quickly"]
      }
    ],
    "summary_note": "You scored 82% on your Initial Career Readiness Assessment. Focus on Practice, Projects, Mentors during Month 1 to bridge your skill gaps."
  },
  "pathway_title": "Career & Employment",
  "completed_at": "2026-12-02T14:10:00+05:30"
}
```

---

## 5. Home Dashboard, 6-Month Journey, Studies, Tasks & Tools (Screens 11–12)

### 5.1 Home Dashboard (Screen 11)
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/home/dashboard/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "greeting": "Hi, Aryan",
  "user": {
    "id": 7,
    "full_name": "Aryan Sharma",
    "first_name": "Aryan",
    "initials": "AS",
    "level": 1,
    "level_title": "Explorer",
    "level_badge": "Level 1 • Explorer",
    "xp_points": 100
  },
  "unread_notifications_count": 2,
  "career_journey_card": {
    "title": "Your Career Journey",
    "month_label": "Month 1 of 6",
    "current_month": 1,
    "total_months": 6,
    "progress_percent": 17
  },
  "this_weeks_focus": {
    "id": 2,
    "session_number": 2,
    "title": "Session 2: Career Clarity",
    "description": "Understand your interests and explore possible paths.",
    "video_url": "",
    "duration_minutes": 25,
    "status": "not_started",
    "progress_percent": 0,
    "cta_text": "Continue"
  },
  "quick_actions": [
    { "key": "tasks", "label": "Tasks", "pending_count": 2 },
    { "key": "studies", "label": "Studies", "total_count": 3 },
    { "key": "community", "label": "Community", "posts_count": 2 },
    { "key": "tools", "label": "Tools", "tools_count": 4 }
  ]
}
```

---

### 5.2 Your Journey Timeline (Screen 12)
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/journey/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "title": "Your Journey",
  "current_month": 1,
  "total_months": 6,
  "overall_progress_percent": 17,
  "milestones": [
    {
      "type": "onboarding",
      "month_number": 0,
      "title": "Assessment & Onboarding",
      "status": "completed",
      "status_label": "Completed",
      "progress_percent": 100,
      "starts_in_days": 0
    },
    {
      "id": 1,
      "type": "month",
      "month_number": 1,
      "title": "Month 1: Self & Career Clarity",
      "short_title": "Self & Career Clarity",
      "description": "Structured sessions and practical tasks for Self & Career Clarity.",
      "status": "in_progress",
      "status_label": "In Progress (17% Complete)",
      "progress_percent": 17,
      "starts_in_days": 0,
      "sessions_count": 3,
      "tasks_count": 2
    },
    {
      "id": 2,
      "type": "month",
      "month_number": 2,
      "title": "Month 2: Skills & Readiness",
      "short_title": "Skills & Readiness",
      "description": "Structured sessions and practical tasks for Skills & Readiness.",
      "status": "locked",
      "status_label": "Starts in 19 days",
      "progress_percent": 0,
      "starts_in_days": 19,
      "sessions_count": 0,
      "tasks_count": 0
    }
  ]
}
```

---

### 5.3 Journey Month Detail
- **Method & URL**: `GET https://synentry.pythonanywhere.com/api/journey/months/1/`
- **Auth**: Bearer Token
- **Response (`200 OK`)**:
```json
{
  "month_number": 1,
  "title": "Month 1: Self & Career Clarity",
  "short_title": "Self & Career Clarity",
  "description": "Structured sessions and practical tasks for Self & Career Clarity.",
  "sessions": [
    {
      "id": 2,
      "month_number": 1,
      "month_title": "Month 1: Self & Career Clarity",
      "session_number": 2,
      "title": "Session 2: Career Clarity",
      "description": "Understand your interests and explore possible paths.",
      "video_url": "",
      "content_markdown": "",
      "duration_minutes": 25,
      "xp_reward": 50,
      "is_weekly_focus": true,
      "status": "not_started",
      "progress_percent": 0
    }
  ],
  "tasks": [
    {
      "id": 1,
      "month_number": 1,
      "month_title": "Month 1: Self & Career Clarity",
      "session_id": 1,
      "title": "Complete Your Personal Strengths Worksheet",
      "description": "List 3 key strengths and 2 real examples where you applied them.",
      "xp_reward": 25,
      "order": 1,
      "is_completed": false,
      "submission_note": "",
      "submission_url": ""
    }
  ]
}
```

---

### 5.4 List Study Sessions & Update Session Progress
- **List**: `GET https://synentry.pythonanywhere.com/api/studies/?month=1`
  - **Response (`200 OK`)**: `{ "sessions": [ ... ] }`
- **Detail**: `GET https://synentry.pythonanywhere.com/api/studies/2/`
- **Update Progress**: `POST https://synentry.pythonanywhere.com/api/studies/2/progress/`
  - **Request Body**:
    ```json
    {
      "progress_percent": 100,
      "status": "completed"
    }
    ```
  - **Response (`200 OK`)**:
    ```json
    {
      "message": "Session progress updated.",
      "session": {
        "id": 2,
        "title": "Session 2: Career Clarity",
        "status": "completed",
        "progress_percent": 100
      },
      "xp_points": 150,
      "level_badge": "Level 1 • Explorer"
    }
    ```

---

### 5.5 List Tasks & Complete Task
- **List**: `GET https://synentry.pythonanywhere.com/api/tasks/?month=1`
  - **Response (`200 OK`)**: `{ "tasks": [ ... ] }`
- **Complete Task**: `POST https://synentry.pythonanywhere.com/api/tasks/1/complete/`
  - **Request Body**:
    ```json
    {
      "is_completed": true,
      "submission_note": "Completed worksheet",
      "submission_url": "https://docs.google.com/document/d/example"
    }
    ```
  - **Response (`200 OK`)**:
    ```json
    {
      "message": "Task updated successfully.",
      "task": {
        "id": 1,
        "title": "Complete Your Personal Strengths Worksheet",
        "is_completed": true,
        "submission_note": "Completed worksheet",
        "submission_url": "https://docs.google.com/document/d/example"
      },
      "xp_points": 175,
      "level_badge": "Level 1 • Explorer"
    }
    ```

---

### 5.6 Career Tools & AI CV Builder
- **List Tools**: `GET https://synentry.pythonanywhere.com/api/tools/`
  - **Response (`200 OK`)**:
    ```json
    [
      {
        "id": 1,
        "name": "AI CV Builder",
        "slug": "ai-cv-builder",
        "description": "Structure your resume with AI-verified industry keywords.",
        "icon": "file-text",
        "is_ai_powered": true,
        "order": 1
      }
    ]
    ```
- **Create AI-Verified CV**: `POST https://synentry.pythonanywhere.com/api/tools/cvs/`
  - **Request Body**:
    ```json
    {
      "title": "My CV 2026",
      "headline": "Full Stack Developer",
      "summary": "Passionate software engineer skilled in Python and Django.",
      "skills": ["Python", "Django", "REST API"],
      "education": [{ "degree": "B.Tech CSE", "year": "2024" }],
      "experience": [],
      "projects": [{ "name": "Synentry App", "tech": "Django" }]
    }
    ```
  - **Response (`201 Created`)**:
    ```json
    {
      "id": 2,
      "title": "My CV 2026",
      "headline": "Full Stack Developer",
      "summary": "Passionate software engineer skilled in Python and Django.",
      "skills": ["Python", "Django", "REST API"],
      "education": [{ "degree": "B.Tech CSE", "year": "2024" }],
      "experience": [],
      "projects": [{ "name": "Synentry App", "tech": "Django" }],
      "pdf_file": null,
      "pdf_url": null,
      "is_ai_verified": true,
      "badge_label": "Verified AI",
      "ai_score": 92,
      "created_at": "2026-12-02T14:15:00+05:30",
      "updated_at": "2026-12-02T14:15:00+05:30"
    }
    ```
- **List User CVs**: `GET https://synentry.pythonanywhere.com/api/tools/cvs/` *(paginated `results`)*
- **Get / Update / Delete CV**: `GET | PATCH | DELETE https://synentry.pythonanywhere.com/api/tools/cvs/<id>/`

---

## 6. Community / Social Feed (Screen 13)

### 6.1 Community Stories (`For You +`, `PK`, `PJ`, `PY`, `IK`)
- **Get Stories**: `GET https://synentry.pythonanywhere.com/api/community/stories/`
  - **Response (`200 OK`)**:
    ```json
    {
      "my_profile": {
        "id": 7,
        "full_name": "Aryan Sharma",
        "first_name": "Aryan",
        "initials": "AS",
        "avatar_url": null,
        "avatar_bg_color": "#7C3AED",
        "level_badge": "Level 1 • Explorer"
      },
      "stories": [
        {
          "id": 1,
          "user": {
            "id": 1,
            "full_name": "Pratik Kumar",
            "first_name": "Pratik",
            "initials": "PK",
            "avatar_url": null,
            "avatar_bg_color": "#FEF3C7",
            "level_badge": "Level 1 • Explorer"
          },
          "caption": "Pratik's weekly progress update!",
          "media_image": null,
          "media_url": null,
          "ring_bg_color": "#FEF3C7",
          "time_ago": "2 hours ago",
          "expires_at": "2026-12-09T14:00:00+05:30",
          "created_at": "2026-12-02T12:00:00+05:30"
        }
      ]
    }
    ```
- **Create Story**: `POST https://synentry.pythonanywhere.com/api/community/stories/`
  - **Request Body**:
    ```json
    {
      "caption": "Finished my Month 1 task!",
      "ring_bg_color": "#E0E7FF"
    }
    ```

---

### 6.2 Community Posts Feed & Create Post
- **Get Feed**: `GET https://synentry.pythonanywhere.com/api/community/posts/?tab=for_you`
  *(Query param `tab`: `for_you` | `following` | `popular`)*
  - **Response (`200 OK`)**:
    ```json
    {
      "count": 2,
      "next": null,
      "previous": null,
      "results": [
        {
          "id": 1,
          "author": {
            "id": 5,
            "full_name": "Rohit Nair",
            "first_name": "Rohit",
            "initials": "RN",
            "avatar_url": null,
            "avatar_bg_color": "#7C3AED",
            "level_badge": "Level 1 • Explorer"
          },
          "content": "Completed my first CV today! Synentry's AI tool really helped me with structure and industry keywords. 🌟",
          "image": null,
          "image_url": null,
          "attached_cv": {
            "id": 1,
            "title": "My CV 2024",
            "headline": "Aspiring Software Engineer",
            "is_ai_verified": true,
            "badge_label": "Verified AI",
            "ai_score": 94
          },
          "likes_count": 42,
          "comments_count": 8,
          "shares_count": 3,
          "is_liked": false,
          "is_bookmarked": false,
          "is_pinned": false,
          "time_ago": "2 hours ago",
          "created_at": "2026-12-02T12:00:00+05:30"
        }
      ]
    }
    ```
- **Create Post**: `POST https://synentry.pythonanywhere.com/api/community/posts/`
  - **Request Body**:
    ```json
    {
      "content": "Excited to share my new AI-verified CV!",
      "attached_cv_id": 2
    }
    ```
  *(Supports `multipart/form-data` if uploading an `image` file).*

---

### 6.3 Post Actions (Like, Comment, Share, Bookmark, Follow)
- **Toggle Like**: `POST https://synentry.pythonanywhere.com/api/community/posts/1/like/`
  - **Request Body**: `{}`
  - **Response (`200 OK`)**: `{ "post_id": 1, "is_liked": true, "likes_count": 43 }`
- **List Comments**: `GET https://synentry.pythonanywhere.com/api/community/posts/1/comments/`
- **Add Comment**: `POST https://synentry.pythonanywhere.com/api/community/posts/1/comments/`
  - **Request Body**: `{ "content": "Awesome progress!" }`
  - **Response (`201 Created`)**:
    ```json
    {
      "id": 1,
      "post": 1,
      "author": {
        "id": 7,
        "full_name": "Aryan Sharma",
        "first_name": "Aryan",
        "initials": "AS",
        "avatar_url": null,
        "avatar_bg_color": "#7C3AED",
        "level_badge": "Level 1 • Explorer"
      },
      "content": "Awesome progress!",
      "time_ago": "Just now",
      "created_at": "2026-12-02T14:20:00+05:30"
    }
    ```
- **Share Post**: `POST https://synentry.pythonanywhere.com/api/community/posts/1/share/`
  - **Response (`200 OK`)**: `{ "post_id": 1, "shares_count": 4 }`
- **Toggle Bookmark**: `POST https://synentry.pythonanywhere.com/api/community/posts/1/bookmark/`
  - **Response (`200 OK`)**: `{ "post_id": 1, "is_bookmarked": true }`
- **List Bookmarks**: `GET https://synentry.pythonanywhere.com/api/community/bookmarks/` *(paginated `results`)*
- **Suggested Members**: `GET https://synentry.pythonanywhere.com/api/community/members/`
  - **Response (`200 OK`)**: `{ "members": [ { "id": 5, "full_name": "Rohit Nair", "initials": "RN", "is_following": false, ... } ] }`
- **Follow / Unfollow User**: `POST https://synentry.pythonanywhere.com/api/community/users/5/follow/`
  - **Response (`200 OK`)**: `{ "target_user_id": 5, "is_following": true }`

---

## 7. Profile, Notifications & Support (Screen 14)

### 7.1 Get & Edit Profile
- **Get Profile**: `GET https://synentry.pythonanywhere.com/api/profile/`
  - **Response (`200 OK`)**: Full `UserProfileSerializer` object (same structure as `user` in `1.4`).
- **Edit Profile**: `PATCH https://synentry.pythonanywhere.com/api/profile/`
  - **Request Body**:
    ```json
    {
      "full_name": "Aryan Sharma",
      "date_of_birth": "15/08/2002",
      "place": "Bengaluru",
      "educational_qualification": "B.Tech CSE",
      "bio": "Building industry-ready skills"
    }
    ```
  - **Response (`200 OK`)**: `{ "message": "Profile updated successfully.", "user": { ... } }`

---

### 7.2 Upload Profile Avatar
- **Method & URL**: `POST https://synentry.pythonanywhere.com/api/profile/avatar/`
- **Headers**: `Authorization: Bearer <access_token>`, `Content-Type: multipart/form-data`
- **Form Data**: `avatar: <image_file>`
- **Response (`200 OK`)**: `{ "message": "Avatar updated successfully.", "user": { "avatar_url": "https://synentry.pythonanywhere.com/media/avatars/photo.jpg", ... } }`

---

### 7.3 Toggle Notifications (`Session reminders & updates`)
- **Method & URL**: `PATCH https://synentry.pythonanywhere.com/api/profile/notifications-toggle/`
- **Request Body**:
```json
{
  "notifications_enabled": false
}
```
- **Response (`200 OK`)**:
```json
{
  "message": "Notification preferences updated.",
  "notifications_enabled": false
}
```

---

### 7.4 Change Phone Number (Send & Verify OTP)
- **Step 1 — Send OTP**: `POST https://synentry.pythonanywhere.com/api/profile/change-phone/send-otp/`
  - **Request Body**: `{ "country_code": "+91", "phone_number": "9988776655" }`
  - **Response (`200 OK`)**:
    ```json
    {
      "message": "Verification code sent to +91 9988776655.",
      "country_code": "+91",
      "phone_number": "9988776655",
      "demo_otp": "5920"
    }
    ```
- **Step 2 — Verify OTP**: `POST https://synentry.pythonanywhere.com/api/profile/change-phone/verify/`
  - **Request Body**: `{ "country_code": "+91", "phone_number": "9988776655", "otp": "5920" }`
  - **Response (`200 OK`)**: `{ "message": "Phone number updated successfully.", "user": { "phone_number": "9988776655", ... } }`

---

### 7.5 In-App Notifications (Bell Icon)
- **List**: `GET https://synentry.pythonanywhere.com/api/notifications/`
  - **Response (`200 OK`)**:
    ```json
    {
      "count": 2,
      "next": null,
      "previous": null,
      "results": [
        {
          "id": 2,
          "title": "Membership Activated!",
          "message": "Your Synentry Career Pass (SYN-2026-8F4C2A) is now active. Choose your pathway to begin!",
          "notification_type": "payment",
          "is_read": false,
          "time_ago": "10 mins ago",
          "created_at": "2026-12-02T14:05:00+05:30"
        }
      ]
    }
    ```
- **Mark Single Read**: `POST https://synentry.pythonanywhere.com/api/notifications/2/read/`
  - **Response (`200 OK`)**: `{ "id": 2, "is_read": true }`
- **Mark All Read**: `POST https://synentry.pythonanywhere.com/api/notifications/read-all/`
  - **Response (`200 OK`)**: `{ "marked_read_count": 2 }`

---

### 7.6 Help FAQs & Support Ticket (`? Help` Button)
- **Get FAQs**: `GET https://synentry.pythonanywhere.com/api/support/help/` *(Public)*
  - **Response (`200 OK`)**:
    ```json
    {
      "faqs": [
        {
          "id": 1,
          "question": "How do I receive my 4-digit verification code?",
          "answer": "Enter your 10-digit mobile number and tap Get Verification Code. You will receive a 4-digit OTP within seconds.",
          "category": "Onboarding",
          "order": 1
        }
      ]
    }
    ```
- **Submit Ticket**: `POST https://synentry.pythonanywhere.com/api/support/help/` *(Public or Auth)*
  - **Request Body**:
    ```json
    {
      "phone_number": "+91 9876543210",
      "subject": "Payment query",
      "message": "Need help with UPI payment."
    }
    ```
  - **Response (`201 Created`)**:
    ```json
    {
      "message": "Support request submitted. Our team will reach out shortly.",
      "ticket": {
        "id": 1,
        "phone_number": "+91 9876543210",
        "subject": "Payment query",
        "message": "Need help with UPI payment.",
        "status": "open",
        "created_at": "2026-12-02T14:25:00+05:30"
      }
    }
    ```

