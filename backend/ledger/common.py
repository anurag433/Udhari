from datetime import date
import hashlib
import hmac
import logging
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_safe
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.views import exception_handler

_security_log = logging.getLogger('udhari.security')


class Conflict(APIException):
    status_code = 409
    default_code = 'conflict'


def require(ok, message):
    if not ok:
        raise ValidationError(message)


def permit(ok):
    if not ok:
        raise PermissionDenied('You do not have permission for this action.')


def current(ok, message):
    if not ok:
        raise Conflict(message)


def string(data, key, size, optional=False):
    value = data.get(key, '' if optional else None)
    require(isinstance(value, str) and len(value.strip()) <= size and (optional or value.strip()), f'Enter a valid {key.replace('_', ' ')} (up to {size} characters).')
    return value.strip()


def uid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise ValidationError('Invalid identifier.')


def integer(value, maximum=100000000):
    require(type(value) is int and 0 < value <= maximum, 'Enter a positive whole number within the allowed range.')
    return value


def day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError('Enter a valid ISO date.')


def digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def csrf_failure(request, reason=''):
    _security_log.warning(
        'request=%s event=csrf_failure path=%s ip=%s',
        getattr(request, 'request_id', '-'),
        request.path if not request.path.startswith(settings.OPERATOR_BASE) else 'private-operations',
        request.META.get('REMOTE_ADDR', 'unknown'),
    )
    return JsonResponse({'code': 'csrf', 'message': 'Refresh the page and try again.', 'field_errors': {}}, status=403)


def errors(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        if getattr(exc, 'default_code', '') == 'not_authenticated':
            response.status_code = 401
        data = response.data
        detail = data.get('detail') if isinstance(data, dict) else None
        response.data = {
            'code': getattr(detail, 'code', getattr(exc, 'default_code', 'invalid')),
            'message': str(detail or (data[0] if isinstance(data, list) else 'Check the submitted fields.')),
            'field_errors': data if isinstance(data, dict) and (not detail) else {},
        }
    return response


@require_safe
def live(request):
    """Lightweight liveness endpoint for UptimeRobot without waking serverless PostgreSQL."""
    response = JsonResponse({'status': 'ok'}, status=200)
    response['Cache-Control'] = 'no-store'
    return response


@require_safe
def health(request):
    """Readiness check verifying database connectivity and schema readiness without exposing internals."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM django_migrations LIMIT 1')
            cursor.fetchone()
    except DatabaseError:
        response = JsonResponse({'status': 'unavailable'}, status=503)
    else:
        response = JsonResponse({'status': 'ok'}, status=200)
    response['Cache-Control'] = 'no-store'
    return response


def not_found(request, exception=None):
    if request.path.startswith('/api/') and not request.path.startswith(settings.OPERATOR_BASE):
        return JsonResponse({'code': 'not_found', 'message': 'Not found.', 'field_errors': {}}, status=404)
    return HttpResponse('Not found', status=404, content_type='text/plain')


def server_error(request):
    if request.path.startswith('/api/'):
        return JsonResponse({'code': 'server_error', 'message': 'An unexpected error occurred.', 'field_errors': {}}, status=500)
    return HttpResponse('Internal server error', status=500, content_type='text/plain')
