import time

from django.conf import settings
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q
from django.shortcuts import redirect
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.authtoken.models import Token


class AdminSessionSecurityMiddleware:
    """
    Enforces two mandatory session-security controls across ALL management routes
    (/dashboard/* and /admin/*) without affecting mobile /api/* endpoints:
      1. Absolute session timeout (non-rolling, prevents indefinite live-refresh sessions).
      2. Mandatory first-login password change before accessing any management route
         (only password-change, logout, and static/media assets are allowed).
    """

    ALLOWED_PREFIXES = (
        '/dashboard/change-password/',
        '/dashboard/logout/',
        '/admin/logout/',
        '/static/',
        '/media/',
    )
    PROTECTED_PREFIXES = (
        '/dashboard/',
        '/admin/',
    )
    PUBLIC_MANAGEMENT_PATHS = (
        '/dashboard/login/',
        '/admin/login/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        user = getattr(request, 'user', None)

        if (
            user is not None
            and user.is_authenticated
            and (user.is_staff or user.is_superuser)
            and any(path.startswith(p) for p in self.PROTECTED_PREFIXES)
        ):
            # 1. Enforce absolute session expiry (non-rolling)
            timeout_seconds = int(getattr(settings, 'ADMIN_SESSION_TIMEOUT_SECONDS', 60 * 60 * 8))
            login_ts = request.session.get('_admin_login_at')
            if login_ts is not None and (time.time() - float(login_ts)) > timeout_seconds:
                logout(request)
                if path not in self.PUBLIC_MANAGEMENT_PATHS:
                    return redirect(f"/dashboard/login/?next={request.get_full_path()}")

            # 2. Enforce first-login forced password change across ALL management entry points
            if (
                user.is_active
                and getattr(user, 'must_change_password', False)
                and not any(path.startswith(p) for p in self.ALLOWED_PREFIXES)
            ):
                return redirect('/dashboard/change-password/')

        return self.get_response(request)


class UsernameOrPhoneBackend(ModelBackend):
    """Allows Admin / Dashboard login via username (preferred) or phone number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = (username or kwargs.get('phone_number') or '').strip()
        if not identifier or not password:
            return None

        UserModel = get_user_model()
        cleaned_phone = ''.join(ch for ch in identifier if ch.isdigit())

        query = Q(username__iexact=identifier)
        if cleaned_phone:
            query |= Q(phone_number=cleaned_phone)

        user = UserModel.objects.filter(query).first()
        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None


class PermanentHeaderTokenAuthentication(BaseAuthentication):
    """
    Non-expiring database token authentication.
    Accepts any of the following in the `Authorization` header:
      - Authorization: <token_key>
      - Authorization: Token <token_key>
      - Authorization: Bearer <token_key>

    Tokens never expire automatically; they are only invalidated when the user calls Logout.
    """

    model = Token

    def authenticate(self, request):
        auth_bytes = get_authorization_header(request)
        if not auth_bytes:
            return None

        try:
            auth_str = auth_bytes.decode('utf-8').strip()
        except UnicodeError:
            raise exceptions.AuthenticationFailed('Invalid token header encoding.')

        if not auth_str:
            return None

        parts = auth_str.split()
        if len(parts) == 1:
            # Direct header: `Authorization: <token>`
            token_key = parts[0]
        elif len(parts) == 2 and parts[0].lower() in ('token', 'bearer'):
            # Also tolerate `Token <token>` or `Bearer <token>`
            token_key = parts[1]
        else:
            raise exceptions.AuthenticationFailed('Invalid Authorization header format.')

        return self.authenticate_credentials(token_key)

    def authenticate_credentials(self, key):
        try:
            token = self.model.objects.select_related('user').get(key=key)
        except self.model.DoesNotExist:
            raise exceptions.AuthenticationFailed('Invalid or logged-out Authorization token.')

        if not token.user.is_active:
            raise exceptions.AuthenticationFailed('User account is inactive.')

        return (token.user, token)

    def authenticate_header(self, request):
        return 'Token'

