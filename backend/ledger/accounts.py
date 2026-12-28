import logging
import re
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .common import digest, require, string
from .models import Answer, Attempt, Grant, User
from operations.credentials import hash_answer, matches_answer
from operations.recovery import invalidate

_security_log = logging.getLogger('udhari.security')
QUESTIONS = ["What was your first school's name?", 'What was your childhood nickname?', 'In what town did your parents meet?', "What was your first pet's name?", "What was your childhood best friend's surname?", "What was your first teacher's surname?"]

def _sec_event(request, event, **fields):
    rid = getattr(request, 'request_id', '-')
    ip = request.META.get('REMOTE_ADDR', 'unknown')
    extras = ' '.join(f'{k}={v}' for k, v in fields.items())
    _security_log.info('request=%s event=%s ip=%s %s', rid, event, ip, extras)

def limit(label, identity, maximum, minutes=15, request=None):
    with transaction.atomic():
        row, _ = Attempt.objects.select_for_update().get_or_create(key=digest(label + ':' + identity))
        if row.since < timezone.now() - timedelta(minutes=minutes):
            row.since, row.count = (timezone.now(), 0)
        if row.count >= maximum:
            if request is not None:
                _sec_event(request, 'rate_limited', scope=label)
            raise Throttled(detail='Too many attempts. Try again later.')
        row.count += 1
        row.save()

def password(data):
    value = data.get('password')
    require(isinstance(value, str) and 15 <= len(value) <= 512, 'Use a password between 15 and 512 characters.')
    return value

def identity(user):
    return {'id': str(user.pk), 'username': user.username, 'full_name': user.full_name}

def factors(data):
    answers = data.get('answers')
    require(isinstance(answers, list) and len(answers) == 3, 'Select three recovery questions.')
    result = {}
    for item in answers:
        require(isinstance(item, dict), 'Invalid recovery answer.')
        question = item.get('question')
        require(type(question) is int and 0 <= question < len(QUESTIONS) and (question not in result), 'Choose three different questions.')
        result[question] = string(item, 'answer', 200).casefold()
    return result

@api_view(['GET'])
@permission_classes([AllowAny])
def session(request):
    token = get_token(request)
    payload = {
        'user': identity(request.user) if request.user.is_authenticated else None,
        'questions': QUESTIONS,
    }
    if settings.CORS_ALLOWED_ORIGINS:
        payload['csrf_token'] = token
    return Response(payload)

@api_view(['POST'])
@permission_classes([AllowAny])
def auth(request, action):
    SessionAuthentication().enforce_csrf(request)
    data = request.data
    require(isinstance(data, dict), 'Expected a JSON object.')
    username = string(data, 'username', 30).lower() if action != 'recover/reset' else ''
    limit(action + '-ip', request.META.get('REMOTE_ADDR', 'unknown'), 40, request=request)
    if username:
        limit(action + '-account', username, 10, request=request)
    if action == 'register':
        require(re.fullmatch('[a-z0-9_.]{3,30}', username), 'Use 3–30 letters, numbers, underscores or periods.')
        name, pwd, answers = (string(data, 'full_name', 80), password(data), factors(data))
        code = secrets.token_urlsafe(24)
        try:
            with transaction.atomic():
                user = User.objects.create_user(username=username, password=pwd, full_name=name, recovery_hash=make_password(code))
                Answer.objects.bulk_create([Answer(user=user, question=q, digest=hash_answer(a)) for q, a in answers.items()])
        except IntegrityError:
            _sec_event(request, 'register_duplicate', username=username)
            raise ValidationError('That username is already in use.')
        login(request, user)
        _sec_event(request, 'user_registered', user_id=user.pk)
        payload = {'user': identity(user), 'recovery_code': code}
        if settings.CORS_ALLOWED_ORIGINS:
            payload['csrf_token'] = get_token(request)
        return Response(payload, status=201)
    if action == 'login':
        pwd = data.get('password')
        require(isinstance(pwd, str) and len(pwd) <= 512, 'Invalid username or password.')
        user = authenticate(request, username=username, password=pwd)
        if user is None:
            _sec_event(request, 'login_failed', username=username or '-')
        require(user is not None, 'Invalid username or password.')
        login(request, user)
        _sec_event(request, 'login_succeeded', user_id=user.pk)
        payload = identity(user)
        if settings.CORS_ALLOWED_ORIGINS:
            payload['csrf_token'] = get_token(request)
        return Response(payload)
    if action == 'recover/start':
        return Response({'questions': list(range(len(QUESTIONS)))})
    if action == 'recover/verify':
        answers, code = (factors(data), string(data, 'recovery_code', 100))
        user = User.objects.filter(username=username, is_active=True).first()
        expected = dict(Answer.objects.filter(user=user).values_list('question', 'digest'))
        dummy = make_password(secrets.token_urlsafe(20))
        matches = [matches_answer(a, expected.get(q, dummy)) for q, a in answers.items()]
        code_ok = check_password(code, user.recovery_hash if user else dummy)
        if not (user and all(matches) and code_ok):
            _sec_event(request, 'recover_verify_failed', username=username or '-')
        require(user and all(matches) and code_ok, 'Recovery details could not be verified.')
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=user.pk)
            require(check_password(code, user.recovery_hash), 'Recovery details could not be verified.')
            for answer in Answer.objects.filter(user=user,question__in=answers).exclude(digest__startswith='answer-v2:'):
                answer.digest=hash_answer(answers[answer.question])
                answer.save(update_fields=['digest'])
            Grant.objects.filter(user=user).delete()
            secret = secrets.token_urlsafe(40)
            Grant.objects.create(user=user, digest=digest(secret))
            request.session.cycle_key()
            request.session['reset_grant'] = secret
        _sec_event(request, 'recover_verify_succeeded', user_id=user.pk)
        return Response({'verified': True})
    pwd = password(data)
    raw_grant = request.session.get('reset_grant', '')
    require(bool(raw_grant), 'Recovery session expired.')
    with transaction.atomic():
        grant_digest = digest(raw_grant)
        candidate = Grant.objects.filter(digest=grant_digest).values_list('user_id', flat=True).first()
        if not candidate:
            _sec_event(request, 'recover_reset_expired')
        require(candidate, 'Recovery session expired.')
        user = User.objects.select_for_update().get(pk=candidate)
        grant = Grant.objects.filter(user=user, digest=grant_digest, created_at__gte=timezone.now() - timedelta(minutes=10)).first()
        if not grant:
            _sec_event(request, 'recover_reset_expired', user_id=user.pk)
        require(grant, 'Recovery session expired.')
        code = secrets.token_urlsafe(24)
        user.set_password(pwd)
        invalidate(user)
        user.recovery_hash = make_password(code)
        user.save()
        Grant.objects.filter(user=user).delete()
        logout(request)
    _sec_event(request, 'recover_reset_succeeded', user_id=user.pk)
    return Response({'recovery_code': code})

@api_view(['GET', 'PATCH'])
def me(request):
    if request.method == 'PATCH':
        request.user.full_name = string(request.data, 'full_name', 80)
        request.user.save(update_fields=['full_name'])
    return Response(identity(request.user))

@api_view(['POST'])
def change_password(request):
    limit('password', str(request.user.pk), 10, request=request)
    pwd = password(request.data)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        ok = isinstance(request.data.get('current_password'), str) and len(request.data['current_password']) <= 512 and user.check_password(request.data['current_password'])
        if not ok:
            _sec_event(request, 'password_change_failed', user_id=user.pk)
        require(ok, 'Current password is incorrect.')
        user.set_password(pwd)
        invalidate(user)
        user.save()
        Grant.objects.filter(user=user).delete()
        update_session_auth_hash(request, user)
    _sec_event(request, 'password_change_succeeded', user_id=user.pk)
    return Response({'updated': True})

@api_view(['POST'])
def signout(request):
    logout(request)
    return Response({'signed_out': True})
