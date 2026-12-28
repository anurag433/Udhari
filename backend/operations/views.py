from pathlib import Path
import re
from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import FileResponse, HttpResponse
from django.middleware.csrf import get_token, rotate_token
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from django.contrib.auth.hashers import check_password, make_password
import secrets
from ledger.models import User, Grant, Answer
from . import serializers as forms
from . import recovery
from .credentials import keyed
from .models import AccountAlert, AssistanceFactor, RecoveryCase, SecurityEvent, OperatorSession
from .security import COOKIE, allowed_ip, audit, locked_session, otp_stage, password_stage, throttle

def hidden():
    return HttpResponse('Not found',status=404,content_type='text/plain')

def policy(response):
    response['Cache-Control']='no-store, private'
    response['Referrer-Policy']='no-referrer'
    response['X-Frame-Options']='DENY'
    response['X-Content-Type-Options']='nosniff'
    response['Permissions-Policy']='camera=(), microphone=(), geolocation=(), payment=(), usb=()'
    response['Content-Security-Policy']="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    return response

def cookie(response,raw):
    response.set_cookie(COOKIE,raw,path=settings.OPERATOR_BASE,secure=settings.PRODUCTION,httponly=True,samesite='Strict')
    return response

@csrf_exempt
def page(request,entry='home',asset=None):
    with transaction.atomic():
        if not allowed_ip(request) or request.user.is_authenticated:
            audit(request,'page_denied',False)
            return hidden()
        login_asset=asset and re.fullmatch(r'index-[A-Za-z0-9_-]+\.(js|css)',asset)
        if (entry=='home' or asset and not login_asset) and not locked_session(request,touch=False):
            audit(request,'page_denied',False)
            return hidden()
    if request.method not in ('GET','HEAD'):return hidden()
    root=settings.OPERATOR_DIST
    if asset:
        if Path(asset).name!=asset or not asset.endswith(('.js','.css')):return hidden()
        file=root/'assets'/asset
    else:
        get_token(request)
        file=root/'index.html'
    if not file.is_file():return hidden()
    mime='text/javascript' if asset and asset.endswith('.js') else 'text/css' if asset else 'text/html'
    return FileResponse(file.open('rb'),content_type=mime)

def read(data,schema):
    form=schema(data=data)
    form.is_valid(raise_exception=True)
    return form.validated_data

def paged(query,page,render):
    start=(page-1)*20
    return {'count':query.count(),'page':page,'results':[render(row) for row in query[start:start+20]]}

def directory():
    configured=AssistanceFactor.objects.filter(user_id=OuterRef('pk'),user__is_staff=False,user__is_superuser=False,user__answer__isnull=False)
    return User.objects.annotate(recovery_configured=Exists(configured)).only(
        'id','username','full_name','date_joined','last_login','is_active')

def user_data(user): return forms.Directory(user).data

def case_data(case,session):
    active=case.state in recovery.LIVE
    state='expired' if active and case.expires_at<=timezone.now() else case.state
    return {'id':case.pk,'username':case.user.username,'user_id':case.user_id,'state':state,'failures':case.failures,
            'created_at':case.created_at,'expires_at':case.expires_at,'can_issue':state=='verified' and case.session_id==session.pk}

def event_data(e):
    return {'id':e.pk,'action':e.action,'success':e.success,'operator_id':e.operator_id,'target_id':e.target_id,
            'created_at':e.created_at,'ip':e.ip,'request_id':e.request_id}

def denied(message='Verification failed.',status=400):
    return Response({'message':message},status=status)

def authenticated(request,session,action,entity):
    op=session.operator
    if action=='openapi.json':
        return FileResponse(Path(__file__).with_name('openapi.json').open('rb'),content_type='application/json')
    if action=='logout':
        read(request.data,forms.Empty)
        session.revoked=True
        session.save(update_fields=['revoked'])
        audit(request,'operator_logout',True,op)
        response=Response({'done':True})
        response.delete_cookie(COOKIE,path=settings.OPERATOR_BASE,samesite='Strict')
        return response
    if action=='settings':
        return Response({'username':op.username,'id':op.pk,'two_factor':'Authenticator app','idle_minutes':15,
                         'expires_at':session.expires_at,'created_at':op.created_at})
    if action=='revoke':
        data=read(request.data,forms.Reauth)
        throttle(request,'reauth',str(op.pk))
        valid=check_password(data['password'],op.password_hash)
        audit(request,'revoke_other_sessions',valid,op)
        if not valid:return denied()
        count=OperatorSession.objects.filter(operator=op,revoked=False).exclude(pk=session.pk).update(revoked=True)
        return Response({'revoked':count})
    if action=='overview':
        rows=directory()
        return Response({'total':rows.count(),'active':rows.filter(is_active=True).count(),'inactive':rows.filter(is_active=False).count(),
            'requests':RecoveryCase.objects.count(),'completed':RecoveryCase.objects.filter(state='completed').count(),
            'failed':SecurityEvent.objects.filter(success=False,action__in=['identity_check','assisted_reset']).count(),
            'recent_users':[user_data(u) for u in rows.order_by('-date_joined')[:5]],
            'events':[event_data(e) for e in SecurityEvent.objects.order_by('-id')[:6]]})
    if action=='users':
        data=read(request.query_params,forms.UserQuery)
        rows=directory()
        if data['status']!='all':rows=rows.filter(is_active=data['status']=='active')
        term=data['search']
        if term:rows=rows.filter(Q(username__icontains=term)|Q(full_name__icontains=term))
        rows=rows.order_by({'username':'username','oldest':'date_joined','newest':'-date_joined'}[data['sort']],'id')
        audit(request,'directory_lookup',True,op)
        return Response(paged(rows,data['page'],user_data))
    if action=='user':
        user=directory().filter(pk=entity).first()
        audit(request,'account_lookup',bool(user),op,user)
        return Response(user_data(user)) if user else hidden()
    if action in ('cases','events'):
        data=read(request.query_params,forms.PageQuery)
        if action=='events':
            return Response(paged(SecurityEvent.objects.order_by('-id'),data['page'],event_data))
        return Response(paged(RecoveryCase.objects.select_related('user').order_by('-created_at','id'),data['page'],lambda c:case_data(c,session)))
    if action=='open':
        data=read(request.data,forms.Reauth)
        throttle(request,'case_open',str(op.pk),30)
        user=User.objects.select_for_update(no_key=True).filter(pk=entity).first()
        if not user:return hidden()
        throttle(request,'case_reauth',str(op.pk))
        if not check_password(data['password'],op.password_hash):
            audit(request,'case_reauth',False,op,user)
            return denied()
        case=recovery.start(request,session,user)
        return Response(case_data(case,session),status=201) if case else denied('This account has no eligible assisted recovery configuration.',409)
    if action=='issue':
        data=read(request.data,forms.Reauth)
        throttle(request,'reauth',str(op.pk))
        code=recovery.issue(request,session,entity,data['password'])
        return Response({'code':code}) if code else denied('Authorization expired or verification failed.')
    return hidden()

class BrowserIdentity(BaseAuthentication):
    def authenticate(self,request):
        user=request._request.user
        return (user,None) if user.is_authenticated else None

def private_api(action,method='GET'):
    @api_view([method])
    @authentication_classes([BrowserIdentity])
    @permission_classes([AllowAny])
    @throttle_classes([])
    def endpoint(request,entity=None):
        return dispatch(request,action,entity)
    def restricted(request,entity=None):
        if request.method!=method:
            audit(request,'method_denied',False)
            return hidden()
        return endpoint(request,entity=entity)
    # DRF performs its explicit CSRF check after authorization in dispatch.
    return csrf_exempt(restricted)

@transaction.atomic
def dispatch(request,action,entity):
    if not allowed_ip(request) or request._request.user.is_authenticated:
        audit(request,'access_denied',False)
        return hidden()
    try:
        session=None
        if action!='login':
            session=locked_session(request,verified=action!='otp')
            if not session:
                audit(request,'access_denied',False)
                return hidden()
        if request.method!='GET':SessionAuthentication().enforce_csrf(request)
        if action not in ('users','events','cases'):read(request.query_params,forms.Empty)
        if action=='login':
            data=read(request.data,forms.Login)
            throttle(request,'login',data['username'].lower(),10)
            created=password_stage(request,data)
        elif action=='otp':
            data=read(request.data,forms.OTP)
            throttle(request,'otp',str(session.operator_id))
            created=otp_stage(request,session,data['otp'])
        else:
            throttle(request,'operator_api',str(session.operator_id),600)
            return authenticated(request,session,action,entity)
        if not created:return denied()
        rotate_token(request)
        return cookie(Response({'next':'otp' if action=='login' else 'home'}),created[1])
    except APIException as exc:
        audit(request,'request_rejected',False,session.operator if session else None)
        return denied('Request rejected.' if exc.status_code!=429 else 'Too many attempts. Try again later.',exc.status_code)

def assisted(action,schema):
    @api_view(['POST'])
    @permission_classes([AllowAny])
    def endpoint(request):
        SessionAuthentication().enforce_csrf(request)
        data=read(request.data,schema)
        throttle(request,'user_'+action,data['username'].lower(),5)
        with transaction.atomic():
            success=(recovery.challenge if action=='challenge' else recovery.redeem)(request,data)
        if not success:
            return denied()
        payload = {'done': True}
        if settings.CORS_ALLOWED_ORIGINS:
            payload['csrf_token'] = get_token(request)
        return Response(payload)
    return endpoint

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def configure_factor(request,kind):
    data=read(request.data,forms.Reauth)
    throttle(request,'credential_change',str(request.user.pk),8)
    with transaction.atomic():
        user=User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
        if not check_password(data['password'],user.password):
            audit(request,'credential_change',False,target=user)
            return denied()
        if kind=='assistance' and (user.is_staff or user.is_superuser or not Answer.objects.filter(user=user).exists()):
            return denied('Assisted recovery is unavailable for this account.',409)
        value=secrets.token_urlsafe(32)
        recovery.invalidate(user)
        Grant.objects.filter(user=user).delete()
        if kind=='assistance':
            AssistanceFactor.objects.update_or_create(user=user,defaults={'digest':keyed('assistance-factor',value)})
        else:
            user.recovery_hash=make_password(value)
            user.save(update_fields=['recovery_hash'])
        audit(request,'credential_change',True,target=user)
    return Response({'code':value})

@api_view(['GET'])
def alerts(request):
    return Response(list(AccountAlert.objects.filter(user=request.user).order_by('-created_at').values('id','message','created_at')[:30]))
