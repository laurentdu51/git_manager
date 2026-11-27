from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.http import JsonResponse
from django.urls import NoReverseMatch, reverse
from functools import wraps
import hmac
import time

from .utils import get_client_ip


class LoginRequiredMiddleware:
    """Exige une session connectée sur toutes les vues, sauf exceptions.

    Sont publics : la page de login, l'admin (qui gère sa propre auth),
    les fichiers statiques et le healthcheck. Les endpoints /api/ acceptent
    aussi un token Bearer valide afin de préserver les clients API.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if not self._is_exempt(path) and not self._is_authenticated(request):
            if self._has_invalid_api_token(request):
                return JsonResponse({'error': 'Jeton API invalide'}, status=401)
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        return self.get_response(request)

    @staticmethod
    def _is_exempt(path):
        if path == settings.LOGIN_URL or path.startswith('/admin/'):
            return True
        if path.startswith(settings.STATIC_URL):
            return True
        try:
            return path == reverse('git_manager:api_health')
        except NoReverseMatch:
            return path == '/api/health/'

    @staticmethod
    def _is_authenticated(request):
        if request.user.is_authenticated:
            return True
        token = getattr(settings, 'API_TOKEN', None)
        if not token or not request.path_info.startswith('/api/'):
            return False
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return False
        return hmac.compare_digest(auth_header[7:], token)

    @staticmethod
    def _has_invalid_api_token(request):
        token = getattr(settings, 'API_TOKEN', None)
        if not token or not request.path_info.startswith('/api/'):
            return False
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header:
            return False
        if not auth_header.startswith('Bearer '):
            return True
        return not hmac.compare_digest(auth_header[7:], token)


def api_auth_required(view_func):
    """Vérifie le token Bearer, ou une session connectée, sur les endpoints API."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if request.user.is_authenticated:
            return view_func(request, *args, **kwargs)

        token = getattr(settings, 'API_TOKEN', None)
        if token:
            auth_header = request.META.get('HTTP_AUTHORIZATION', '')
            if not auth_header.startswith('Bearer ') or not hmac.compare_digest(
                    auth_header[7:], token):
                return JsonResponse({'error': 'Authentification requise'}, status=401)
        return view_func(request, *args, **kwargs)
    return wrapped


def rate_limit(requests_per_minute=60, key_prefix='rate_limit'):
    """Decorator for rate limiting API endpoints."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            ip = get_client_ip(request)
            cache_key = f'{key_prefix}_{ip}'
            now = time.time()

            request_data = cache.get(cache_key)
            if request_data is None:
                request_data = {'count': 0, 'start_time': now}

            elapsed = now - request_data['start_time']
            if elapsed > 60:
                request_data = {'count': 0, 'start_time': now}

            request_data['count'] += 1
            cache.set(cache_key, request_data, 65)

            if request_data['count'] > requests_per_minute:
                return JsonResponse({
                    'error': 'Rate limit exceeded',
                    'retry_after': int(60 - elapsed)
                }, status=429)

            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
