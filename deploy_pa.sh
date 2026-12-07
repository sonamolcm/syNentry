#!/usr/bin/env bash
set -e

echo '=== 1. Creating .env for synentry.pythonanywhere.com ==='
if [ ! -f .env ]; then
cat << 'EOF' > .env
SECRET_KEY=synentry-prod-secret-key-9f8a7b6c5d4e3f2a1b
DEBUG=False
ALLOWED_HOSTS=synentry.pythonanywhere.com,www.synentry.pythonanywhere.com,127.0.0.1,localhost
CSRF_TRUSTED_ORIGINS=https://synentry.pythonanywhere.com

DB_ENGINE=django.db.backends.sqlite3
DB_NAME=db.sqlite3

OTP_DEMO_MODE=True
RAZORPAY_DEMO_MODE=True
MEMBERSHIP_FEE_INR=340
EOF
fi

echo '=== 2. Creating Python 3.12 virtualenv (venv) ==='
python3.12 -m venv venv
source venv/bin/activate

echo '=== 3. Installing packages ==='
pip install --upgrade pip
pip install -r requirements.txt

echo '=== 4. Running database migrations & seed data ==='
python manage.py migrate
python manage.py seed_synentry
python manage.py collectstatic --noinput

echo '=== DONE! Now configure the Web tab on PythonAnywhere and click Reload! ==='
