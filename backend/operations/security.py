import ipaddress
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from rest_framework.exceptions import Throttled
from .credentials import keyed, valid_step, vault
from .models import PlatformOperator, OperatorSession, SecurityEvent

COOKIE = 'udhari_ops'
IDLE = timedelta(minutes=15)
DUMMY = make_password(secrets.token_urlsafe(32))

def peer(request):
    try: return ipaddress.ip_address(request.META.get('REMOTE_ADDR',''))
    except ValueError: return None

def allowed_ip(request):
    address = peer(request)
    return not settings.OPERATOR_NETWORKS or (
        address is not None and any(address in network for network in settings.OPERATOR_NETWORKS)
    )

def audit(request,action,success,operator=None,target=None):
    addr = peer(request)
    SecurityEvent.objects.create(action=action, success=success, operator=operator, target=target,
        ip=str(addr) if addr else None, request_id=request.request_id)

def throttle(request,action,identity='',maximum=5):
    from ledger.accounts import limit
    try:
        limit('ops-ip-'+action,str(peer(request)),max(25,maximum))
        if identity: limit('ops-subject-'+action,identity,maximum)
    except Throttled:
        audit(request,action+'_limited',False)
        raise

def locked_session(request, verified=True, touch=True):
    raw=request.COOKIES.get(COOKIE,'')
    if not raw or len(raw)>100: return None
    digest=keyed('ops-session',raw)
    operator_id=OperatorSession.objects.filter(digest=digest).values_list('operator_id',flat=True).first()
    if not operator_id:return None
    # Other transactions may append audit events referencing this operator while we hold the lock.
    operator=PlatformOperator.objects.select_for_update(no_key=True).get(pk=operator_id)
    session=OperatorSession.objects.select_for_update(no_key=True).filter(digest=digest,operator=operator,revoked=False).first()
    if not session or not operator.active:return None
    now=timezone.now()
    if session.expires_at<=now or session.last_seen+IDLE<=now:
        session.revoked=True
        session.save(update_fields=['revoked'])
        audit(request,'session_expired',True,operator)
        return None
    if session.verified!=verified:return None
    if touch:
        session.last_seen=now
        session.save(update_fields=['last_seen'])
    session.operator=operator
    return session

def new_session(operator,verified):
    token=secrets.token_urlsafe(40)
    session=OperatorSession.objects.create(operator=operator,digest=keyed('ops-session',token),verified=verified,
        expires_at=timezone.now()+(timedelta(hours=4) if verified else timedelta(minutes=3)))
    return session,token

def password_stage(request,data):
    name=data['username'].lower()
    operator=PlatformOperator.objects.select_for_update(no_key=True).filter(username=name).first()
    ok=check_password(data['password'],operator.password_hash if operator else DUMMY)
    if not ok or not operator or not operator.active:
        audit(request,'password_login',False,operator)
        return None
    previous=request.COOKIES.get(COOKIE,'')
    if previous and len(previous)<=100:
        OperatorSession.objects.filter(operator=operator,digest=keyed('ops-session',previous)).update(revoked=True)
    audit(request,'password_login',True,operator)
    return new_session(operator,False)

def otp_stage(request,session,otp):
    operator=session.operator
    seed=vault().decrypt(operator.encrypted_totp.encode()).decode()
    step=valid_step(seed,otp,operator.last_step)
    if step is None:
        audit(request,'totp_login',False,operator)
        return None
    operator.last_step=step
    operator.save(update_fields=['last_step'])
    session.revoked=True
    session.save(update_fields=['revoked'])
    audit(request,'operator_login',True,operator)
    return new_session(operator,True)
