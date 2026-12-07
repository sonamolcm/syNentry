# Synentry Backend API (Django + DRF + MySQL)

Complete Python Django REST backend for the **Synentry** mobile application (`venv` virtual environment, project `project`, app `app`, MySQL database).

---

## 1. Setup & Run Instructions (Windows PowerShell)

### Step 1: Activate `venv`
```powershell
.\venv\Scripts\Activate.ps1
```

### Step 2: Configure MySQL Credentials in `.env`
Update `.env` with your local MySQL credentials:
```env
DB_ENGINE=django.db.backends.mysql
DB_NAME=synentry_db
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_HOST=127.0.0.1
DB_PORT=3306
```

### Step 3: Create MySQL Database, Migrate & Seed App Data
```powershell
python manage.py init_mysql_db
python manage.py migrate
python manage.py seed_synentry
```

*(Optional) Create Admin Superuser:*
```powershell
python manage.py createsuperuser
```

### Step 4: Start the Development Server
```powershell
python manage.py runserver
```
- **API Root / Health**: `http://127.0.0.1:8000/`
- **Interactive Swagger UI**: `http://127.0.0.1:8000/api/docs/`
- **ReDoc API Docs**: `http://127.0.0.1:8000/api/redoc/`
- **Django Admin**: `http://127.0.0.1:8000/admin/`

---

## 2. Screen-by-Screen API Reference

All protected endpoints use JWT Bearer auth:
```http
Authorization: Bearer <access_token>
```

### A. Phone Auth & Account Creation (Screens 1, 2, 3)
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/auth/send-otp/` | Send 4-digit OTP (`country_code`, `phone_number`) |
| `POST` | `/api/auth/resend-otp/` | Resend 4-digit OTP |
| `POST` | `/api/auth/verify-otp/` | Verify 4-digit OTP (`phone_number`, `otp`) -> returns JWT `tokens` & `onboarding_step` |
| `POST` | `/api/auth/register/` | Complete Create Account (`full_name`, `date_of_birth` (`DD/MM/YYYY` or `YYYY-MM-DD`), `place`, `educational_qualification`) |
| `POST` | `/api/auth/token/refresh/` | Refresh JWT access token |
| `POST` | `/api/auth/logout/` | Blacklist refresh token & logout |

### B. Membership & Razorpay ₹340 Checkout (Screens 4, 5, 6, 7)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/membership/plan/` | Fetch ₹340 Membership plan, 4 benefits, supported UPI/Card/NetBanking info |
| `POST` | `/api/membership/create-order/` | Create Razorpay order (`₹340` / `34000` paise) |
| `POST` | `/api/membership/verify-payment/` | Verify Razorpay signature (or Demo payment) & activate Career Pass |
| `POST` | `/api/membership/cancel-payment/` | Record cancelled payment (`"Payment cancelled. Please try again."`) |
| `GET` | `/api/membership/history/` | List user's payment history |

### C. Choose Your Pathway (Screen 8)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/pathways/` | List all 4 pathways (`Career & Employment`, `Business & Entrepreneurship`, `Social Entrepreneurship`, `Freelancing & Independent Work`) |
| `POST` | `/api/pathways/select/` | Select pathway (`pathway_id` or `pathway_slug`) |

### D. Initial Assessment & Readiness Report (Screens 9 & 10)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/assessments/initial/` | Fetch Step 1..3 assessment questions, video URLs, options & saved answers |
| `POST` | `/api/assessments/answer/` | Save answer for a single step (`Next` button) |
| `POST` | `/api/assessments/submit/` | Submit assessment & calculate Readiness Score (`%`), Key Strengths, Skill Gaps & Next Steps |
| `GET` | `/api/assessments/report/` | Get Readiness Score summary report |
| `GET` | `/api/assessments/report/detailed/` | Get Detailed Report (`See Detailed Report` button) |

### E. Home Dashboard, 6-Month Journey, Tasks, Studies & Tools (Screens 11 & 12)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/home/dashboard/` | Home screen data (`Hi, <FirstName>`, `Level 1 • Explorer`, `Month 1 of 6`, `THIS WEEK'S FOCUS`, Quick Action counts) |
| `GET` | `/api/journey/` | Full 6-month timeline (`Assessment & Onboarding` + `Month 1..6` with `In Progress` & `Starts in X days`) |
| `GET` | `/api/journey/months/<month_number>/` | Sessions & tasks for a specific month |
| `GET` | `/api/studies/` | List study sessions (`?month=1`) |
| `GET` | `/api/studies/<id>/` | Study session detail |
| `POST` | `/api/studies/<id>/progress/` | Update session progress (`Continue` button) & earn XP |
| `GET` | `/api/tasks/` | List tasks (`?month=1`) |
| `POST` | `/api/tasks/<id>/complete/` | Mark task complete & earn XP |
| `GET` | `/api/tools/` | List Career Tools (`AI CV Builder`, `AI Mock Interview`, etc.) |
| `GET/POST` | `/api/tools/cvs/` | List / create AI-verified CVs (`Verified AI` badge) |
| `GET/PATCH/DELETE` | `/api/tools/cvs/<id>/` | Retrieve / update / delete CV |

### F. Community / Social Feed (Screen 13)
| Method | Endpoint | Description |
|---|---|---|
| `GET/POST` | `/api/community/stories/` | List top member stories (`For You +`, `PK`, `PJ`, `PY`, `IK`) & post story |
| `GET/POST` | `/api/community/posts/` | List feed (`?tab=for_you`, `?tab=following`, `?tab=popular`) & create post (with optional `attached_cv_id` or `image`) |
| `GET/DELETE` | `/api/community/posts/<id>/` | View or delete own post |
| `POST` | `/api/community/posts/<id>/like/` | Like / unlike post |
| `GET/POST` | `/api/community/posts/<id>/comments/` | List / add post comments |
| `POST` | `/api/community/posts/<id>/share/` | Increment share count |
| `POST` | `/api/community/posts/<id>/bookmark/` | Bookmark / unbookmark post |
| `GET` | `/api/community/bookmarks/` | List saved/bookmarked posts |
| `GET` | `/api/community/members/` | Discover community members |
| `POST` | `/api/community/users/<user_id>/follow/` | Follow / unfollow a member |

### G. Profile, Notifications & Help (Screens 1, 2, 11, 13, 14)
| Method | Endpoint | Description |
|---|---|---|
| `GET/PATCH` | `/api/profile/` | Get or edit profile (`Aryan Sharma`, `Edit Profile`) |
| `POST` | `/api/profile/avatar/` | Upload profile avatar (`multipart/form-data`, key `avatar`) |
| `PATCH` | `/api/profile/notifications-toggle/` | Toggle `notifications_enabled` (`Session reminders & updates`) |
| `POST` | `/api/profile/change-phone/send-otp/` | Send OTP to new phone number |
| `POST` | `/api/profile/change-phone/verify/` | Verify OTP & update phone number |
| `GET` | `/api/notifications/` | List user notifications (Bell icon) |
| `POST` | `/api/notifications/<id>/read/` | Mark notification read |
| `POST` | `/api/notifications/read-all/` | Mark all notifications read |
| `GET/POST` | `/api/support/help/` | Get Help FAQs or submit support request (`? Help` button) |

