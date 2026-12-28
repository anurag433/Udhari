import hmac
import secrets
from datetime import timedelta
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from ledger.models import Answer, Grant, User
from .credentials import keyed, matches_answer, hash_answer, PREFIX
from .models import RecoveryCase, AssistanceFactor, AccountAlert
from .security import audit, DUMMY

LIVE = ('pending','verified','issued')

def invalidate(user):
    RecoveryCase.objects.filter(user=user,state__in=LIVE).update(state='revoked',code_digest='',browser_digest='',updated_at=timezone.now())

def eligible(user):
    return user.is_active and not user.is_staff and not user.is_superuser and AssistanceFactor.objects.filter(user=user).exists() and Answer.objects.filter(user=user).exists()

def start(request,session,user):
    if not eligible(user):
        audit(request,'case_unavailable',False,session.operator,user)
        return None
    invalidate(user)
    case=RecoveryCase.objects.create(user=user,session=session,expires_at=timezone.now()+timedelta(minutes=10))
    audit(request,'case_opened',True,session.operator,user)
    return case

def challenge(request,data):
    user=User.objects.select_for_update(no_key=True).filter(username=data['username'].lower(),is_active=True,is_superuser=False,is_staff=False).first()
    case=RecoveryCase.objects.select_for_update(of=('self',)).filter(user=user,state='pending',expires_at__gt=timezone.now(),
        session__verified=True,session__revoked=False,session__operator__active=True,
        session__last_seen__gt=timezone.now()-timedelta(minutes=15),session__expires_at__gt=timezone.now()).first()
    answer=Answer.objects.filter(user=user,question=data['question']).first()
    supplied=data['answer'].strip().casefold()
    valid=matches_answer(supplied,answer.digest if answer else DUMMY)
    factor=AssistanceFactor.objects.filter(user=user).first()
    proof=hmac.compare_digest(keyed('assistance-factor',data['assistance_key']),factor.digest if factor else '0'*64)
    if not (case and answer and valid and factor and proof):
        if case:
            case.failures+=1
            if case.failures>=5:case.state='blocked'
            case.save()
        audit(request,'identity_check',False,case.session.operator if case else None,user)
        return False
    if not answer.digest.startswith(PREFIX):
        answer.digest=hash_answer(supplied)
        answer.save(update_fields=['digest'])
    nonce=secrets.token_urlsafe(32)
    request.session.cycle_key()
    request.session['assisted_browser']=nonce
    case.browser_digest=keyed('verified-browser',nonce)
    case.state='verified'
    case.expires_at=timezone.now()+timedelta(minutes=5)
    case.save()
    audit(request,'identity_check',True,case.session.operator,user)
    return True

def issue(request,session,case_id,password):
    # Session lock is acquired first by the private endpoint. All case writers then lock the user before the case.
    candidate=RecoveryCase.objects.filter(pk=case_id,session=session).values_list('user_id',flat=True).first()
    user=User.objects.select_for_update(no_key=True).filter(pk=candidate).first()
    case=RecoveryCase.objects.select_for_update().filter(pk=case_id,session=session,user=user,state='verified',expires_at__gt=timezone.now()).first()
    valid=check_password(password,session.operator.password_hash)
    if not valid or not case or not eligible(user):
        audit(request,'code_issue',False,session.operator,user)
        return None
    code=secrets.token_urlsafe(32)
    case.code_digest=keyed('temporary-code',code)
    case.state='issued'
    case.expires_at=timezone.now()+timedelta(minutes=15)
    case.save()
    audit(request,'code_issue',True,session.operator,user)
    return code

def redeem(request,data):
    user=User.objects.select_for_update(no_key=True).filter(username=data['username'].lower(),is_active=True,is_staff=False,is_superuser=False).first()
    case=RecoveryCase.objects.select_for_update().filter(user=user,state='issued',expires_at__gt=timezone.now()).first()
    nonce=request.session.get('assisted_browser','')
    if not (case and nonce and hmac.compare_digest(case.browser_digest,keyed('verified-browser',nonce)) and
            hmac.compare_digest(case.code_digest,keyed('temporary-code',data['code']))):
        audit(request,'assisted_reset',False,case.session.operator if case else None,user)
        return False
    case.state='completed'
    case.code_digest=case.browser_digest=''
    case.save()
    invalidate(user)
    Grant.objects.filter(user=user).delete()
    AssistanceFactor.objects.filter(user=user).delete()
    user.set_password(data['password'])
    user.recovery_hash=make_password(None)
    user.save(update_fields=['password','recovery_hash'])
    # Django validates each existing session against the current salted password hash on its next request.
    request.session.flush()
    AccountAlert.objects.create(user=user,message='Your password was reset through assisted recovery. Set up fresh recovery credentials in Profile & security.')
    audit(request,'assisted_reset',True,case.session.operator,user)
    return True
