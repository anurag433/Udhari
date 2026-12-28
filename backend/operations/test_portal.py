"""Authorization and recovery acceptance tests using independent sessions and PostgreSQL row locks."""
import ipaddress
import io
import logging
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.management import call_command, CommandError
from django.db import DatabaseError, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from ledger.models import Answer, Grant, User
from .credentials import hash_answer, keyed, new_seed, totp, valid_step, vault
from .models import AccountAlert, AssistanceFactor, OperatorSession, PlatformOperator, RecoveryCase, SecurityEvent
from .security import COOKIE
from .boundary import PrivateAccessLog

PUBLIC='/api/v1/'
def browser():
    client=APIClient(enforce_csrf_checks=True)
    client.get(PUBLIC+'session')
    return client

def post(client,path,data,**headers):
    headers.setdefault('HTTP_X_CSRFTOKEN',client.cookies['csrftoken'].value)
    return client.post(path,data,format='json',**headers)

class OperationsTest(TransactionTestCase):
    def setUp(self):
        self.base=settings.OPERATOR_BASE
        self.api=self.base+'service/'
        self.password=secrets.token_urlsafe(24)
        self.seed=new_seed()
        self.op=PlatformOperator.objects.create(username='operator',password_hash=make_password(self.password),encrypted_totp=vault().encrypt(self.seed.encode()).decode())
        self.user=User.objects.create_user(username='account',full_name='Account Holder',password=secrets.token_urlsafe(30))
        self.answer=secrets.token_hex(10)
        Answer.objects.create(user=self.user,question=3,digest=hash_answer(self.answer))
        self.factor=secrets.token_urlsafe(32)
        AssistanceFactor.objects.create(user=self.user,digest=keyed('assistance-factor',self.factor))
        self.staff=browser()
        self.claimant=browser()
        self.ident={'username':self.user.username,'question':3,'answer':self.answer,'assistance_key':self.factor}
    def login(self):
        r=post(self.staff,self.api+'login',{'username':self.op.username,'password':self.password})
        self.assertEqual(r.status_code,200)
        old=self.staff.cookies[COOKIE].value
        self.assertEqual(self.staff.get(self.api+'users').status_code,404)
        r=post(self.staff,self.api+'otp',{'otp':totp(self.seed,int(time.time())//30)})
        self.assertEqual(r.status_code,200)
        self.assertNotEqual(old,self.staff.cookies[COOKIE].value)
        self.assertTrue(r.cookies[COOKIE]['httponly'])
        self.assertEqual(r.cookies[COOKIE]['samesite'],'Strict')
    def open(self):
        r=post(self.staff,self.api+'users/'+str(self.user.pk)+'/recovery',{'password':self.password})
        self.assertEqual(r.status_code,201)
        return r.json()['id']
    def verify(self):
        return post(self.claimant,PUBLIC+'auth/assisted/verify',self.ident)
    def issue(self,pk):
        return post(self.staff,self.api+'cases/'+pk+'/issue',{'password':self.password})
    def reset_data(self,pk):
        self.assertEqual(self.verify().status_code,200)
        code=self.issue(pk).json()['code']
        pwd=secrets.token_urlsafe(30)
        return {'username':self.user.username,'password':pwd,'confirm':pwd,'code':code}
    def test_roles_privacy_and_methods(self):
        self.assertEqual(self.staff.get(self.base).status_code,404)
        self.assertEqual(self.staff.options(self.api+'users').status_code,404)
        self.assertEqual(self.staff.get('/admin/').status_code,404)
        self.assertEqual(self.staff.get(self.api+'users',HTTP_X_ADMIN='1',HTTP_X_ROLE='superadmin').status_code,404)
        self.claimant.force_login(self.user)
        post(self.claimant,PUBLIC+'groups',{'name':'Owned group'})
        owner=browser()
        owner.force_login(User.objects.create_user(username='owner',full_name='Group owner'))
        group=post(owner,PUBLIC+'groups',{'name':'Invited group'}).json()
        membership=post(self.claimant,PUBLIC+'groups/join',{'code':group['invite_code']}).json()
        path=PUBLIC+'groups/'+group['id']+'/members/'+membership['member_id']
        self.assertEqual(owner.patch(path,{'role':'admin'},format='json',HTTP_X_CSRFTOKEN=owner.cookies['csrftoken'].value).status_code,200)
        for is_staff in (False,True):
            self.user.is_staff=self.user.is_superuser=is_staff
            self.user.save()
            for url in (self.base,self.base+'sign-in',self.api+'overview'):
                self.assertEqual(self.claimant.get(url).status_code,404)
        self.login()
        self.assertEqual(self.staff.get(PUBLIC+'dashboard').status_code,401)
        for item in (self.staff.get(self.api+'users').json()['results'][0],self.staff.get(self.api+'users/'+str(self.user.pk)).json()):
            self.assertEqual(set(item),{'id','username','full_name','date_joined','last_login','is_active','recovery_configured'})
        self.assertEqual(self.staff.get(self.api+'users',{'fields':'password'}).status_code,400)
        self.assertEqual(post(self.staff,self.api+'logout',{'role':'superadmin'}).status_code,400)
        self.assertEqual(self.staff.get(self.api+'users?search=unmatched').json()['count'],0)
        self.assertEqual(self.staff.get(self.api+'users?status=inactive').json()['count'],0)
    def test_headers_origin_csrf_size_and_ip(self):
        data={'username':self.op.username,'password':self.password}
        url=self.api+'login'
        self.assertEqual(self.staff.post(url,data,format='json').status_code,403)
        self.assertEqual(post(self.staff,url,data,HTTP_X_CSRFTOKEN='invalid').status_code,403)
        self.assertEqual(post(self.staff,url,data,HTTP_ORIGIN='https://different.invalid').status_code,403)
        self.assertEqual(post(self.staff,url,{'padding':'x'*9000}).status_code,413)
        with override_settings(OPERATOR_NETWORKS=(ipaddress.ip_network('192.0.2.0/24'),)):
            self.assertEqual(post(self.staff,url,data,HTTP_X_FORWARDED_FOR='192.0.2.4').status_code,404)
        response=self.staff.get(self.base)
        for header,value in [('Cache-Control','no-store'),('Content-Security-Policy',"frame-ancestors 'none'"),('X-Frame-Options','DENY'),('Referrer-Policy','no-referrer'),('X-Content-Type-Options','nosniff'),('Permissions-Policy','camera=()')]:
            self.assertIn(value,response[header])
    def test_failed_logins_throttled(self):
        for _ in range(10):
            self.assertEqual(post(self.staff,self.api+'login',{'username':'operator','password':'incorrect'}).status_code,400)
        self.assertEqual(post(self.staff,self.api+'login',{'username':'operator','password':self.password}).status_code,429)
        self.assertEqual(SecurityEvent.objects.filter(action='password_login',success=False).count(),10)
    def test_totp_replay_inactivity_logout_and_disable(self):
        data={'username':'operator','password':self.password}
        post(self.staff,self.api+'login',data)
        step=int(time.time())//30
        wrong=next(str(i).zfill(6) for i in range(10) if str(i).zfill(6) not in [totp(self.seed,n) for n in (step-1,step,step+1)])
        self.assertEqual(post(self.staff,self.api+'otp',{'otp':wrong}).status_code,400)
        self.login()
        self.assertEqual(post(self.staff,self.api+'logout',{}).status_code,200)
        self.assertEqual(self.staff.get(self.api+'settings').status_code,404)
        post(self.staff,self.api+'login',data)
        self.op.refresh_from_db()
        self.assertEqual(post(self.staff,self.api+'otp',{'otp':totp(self.seed,self.op.last_step)}).status_code,400)
        self.op.last_step=-1;self.op.save();self.login()
        OperatorSession.objects.filter(verified=True).update(last_seen=timezone.now()-timedelta(minutes=16))
        self.assertEqual(self.staff.get(self.api+'settings').status_code,404)
        self.assertTrue(SecurityEvent.objects.filter(action='session_expired').exists())
        self.op.last_step=-1;self.op.save();self.login()
        self.op.active=False;self.op.save()
        self.assertEqual(self.staff.get(self.api+'settings').status_code,404)
    def test_challenge_fails_closed_and_blocks(self):
        self.login();pk=self.open()
        self.assertEqual(self.issue(pk).status_code,400)
        for changes in ({'question':1},{'answer':'other'},{'assistance_key':'unknown'},{'answer':'other'},{'answer':'other'}):
            self.assertEqual(post(self.claimant,PUBLIC+'auth/assisted/verify',{**self.ident,**changes}).status_code,400)
        self.assertEqual(self.verify().status_code,429)
        case=RecoveryCase.objects.get(pk=pk)
        self.assertEqual((case.state,case.failures,case.code_digest),('blocked',5,''))
        AssistanceFactor.objects.all().delete()
        self.assertEqual(post(self.staff,self.api+'users/'+str(self.user.pk)+'/recovery',{'password':self.password}).status_code,409)
    def test_grant_scope_expiration_and_replacement(self):
        self.login();pk=self.open()
        self.assertEqual(self.verify().status_code,200)
        first=self.staff
        self.staff=browser()
        self.op.last_step=-1;self.op.save();self.login()
        self.assertEqual(self.issue(pk).status_code,400)
        self.staff=first
        self.assertEqual(post(self.staff,self.api+'cases/'+pk+'/issue',{'password':'incorrect'}).status_code,400)
        RecoveryCase.objects.filter(pk=pk).update(expires_at=timezone.now())
        self.assertEqual(self.issue(pk).status_code,400)
        pk=self.open();reset=self.reset_data(pk)
        self.assertEqual(self.issue(pk).status_code,400)
        self.assertEqual(post(browser(),PUBLIC+'auth/assisted/reset',reset).status_code,400)
        self.assertEqual(post(self.claimant,PUBLIC+'auth/assisted/reset',{**reset,'username':'other'}).status_code,400)
        RecoveryCase.objects.filter(pk=pk).update(expires_at=timezone.now())
        self.assertEqual(post(self.claimant,PUBLIC+'auth/assisted/reset',reset).status_code,400)
        self.open()
        self.assertEqual(RecoveryCase.objects.get(pk=pk).code_digest,'')
    def test_simultaneous_redemption_revokes_sessions_and_alerts(self):
        self.login();pk=self.open()
        active=browser();active.force_login(self.user)
        reset=self.reset_data(pk)
        Grant.objects.create(user=self.user,digest=secrets.token_hex(32))
        barrier=Barrier(2)
        def redeem(_):
            c=APIClient(enforce_csrf_checks=True);c.cookies=deepcopy(self.claimant.cookies)
            try:
                barrier.wait(timeout=10)
                return post(c,PUBLIC+'auth/assisted/reset',reset).status_code
            finally:connections.close_all()
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(redeem,range(2))),[200,400])
        self.assertEqual(post(self.claimant,PUBLIC+'auth/assisted/reset',reset).status_code,400)
        self.assertIsNone(active.get(PUBLIC+'session').json()['user'])
        self.assertEqual(Grant.objects.count(),0)
        self.assertEqual(AssistanceFactor.objects.count(),0)
        self.assertEqual(AccountAlert.objects.filter(user=self.user).count(),1)
        self.user.refresh_from_db();self.assertTrue(self.user.check_password(reset['password']))
        case=RecoveryCase.objects.get(pk=pk)
        self.assertEqual((case.state,case.code_digest,case.browser_digest),('completed','',''))
        logs=str(self.staff.get(self.api+'events').json())
        for secret in (self.answer,self.factor,self.password,self.seed,*[reset[k] for k in ('code','password')]):
            self.assertNotIn(secret,logs)
        with self.assertRaises(DatabaseError),transaction.atomic():SecurityEvent.objects.update(success=False)
        with self.assertRaises(DatabaseError),transaction.atomic():SecurityEvent.objects.all().delete()
    def test_totp_standard_vector(self):
        with patch('operations.credentials.time.time',return_value=59):
            seed='GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
            self.assertEqual(valid_step(seed,'287082'),1)
            self.assertIsNone(valid_step(seed,'287082',1))

    def test_console_provisioning_revocation_and_redaction(self):
        out=io.StringIO()
        password='X!' + secrets.token_hex(2)
        with patch('operations.management.commands.platform_admin.sys.stdin.isatty',return_value=False):
            with self.assertRaises(CommandError):
                call_command('platform_admin','create','second',stdout=out)
        with patch('operations.management.commands.platform_admin.sys.stdin.isatty',return_value=True):
            with patch('operations.management.commands.platform_admin.getpass.getpass',side_effect=[password,password,totp(self.seed,int(time.time())//30)]), patch('operations.management.commands.platform_admin.new_seed',return_value=self.seed):
                call_command('platform_admin','create','second',stdout=out)
            created=PlatformOperator.objects.get(username='second')
            self.assertNotEqual(created.password_hash,password)
            self.assertTrue(check_password(password,created.password_hash))
            self.assertNotIn(self.seed,created.encrypted_totp)
            self.assertFalse(User.objects.filter(username='second').exists())
            call_command('platform_admin','disable','second',stdout=out)
            self.assertFalse(PlatformOperator.objects.get(pk=created.pk).active)
        self.assertNotIn(password,out.getvalue())
        record=logging.LogRecord('django.server',logging.INFO,'',1,'GET %s',(self.base+'sign-in',),None)
        PrivateAccessLog().filter(record)
        self.assertNotIn(self.base,record.getMessage())
        self.assertNotIn(self.base,self.staff.get('/api/openapi.json').content.decode())
        self.login()
        self.assertEqual(self.staff.get(self.api+'openapi.json').status_code,200)
        pk=self.open()
        RecoveryCase.objects.filter(pk=pk).update(expires_at=timezone.now())
        OperatorSession.objects.filter(verified=True).update(expires_at=timezone.now())
        call_command('expire_recoveries',stdout=out)
        call_command('expire_recoveries',stdout=out)
        self.assertEqual(SecurityEvent.objects.filter(action='session_expired').count(),1)
        self.assertEqual(RecoveryCase.objects.get(pk=pk).state,'expired')

    def test_operator_password_length_on_change(self):
        out = io.StringIO()
        with patch('operations.management.commands.platform_admin.sys.stdin.isatty', return_value=True):
            for length in (5, 11):
                candidate = 'X!' + secrets.token_hex(5)[:length - 2]
                with self.subTest(length=length), patch('getpass.getpass', return_value=candidate):
                    with self.assertRaisesMessage(CommandError, '6-10 characters'):
                        call_command('platform_admin', 'password', self.op.username, stdout=out)
            self.op.refresh_from_db()
            self.assertTrue(check_password(self.password, self.op.password_hash))
            replacement = 'X!' + secrets.token_hex(4)
            with patch('getpass.getpass', side_effect=[replacement, replacement]):
                call_command('platform_admin', 'password', self.op.username, stdout=out)
        self.password = replacement
        self.login()

    def test_tls_cookie_policy_and_reauthentication(self):
        with override_settings(PRODUCTION=True):
            self.login()
        self.assertTrue(self.staff.cookies[COOKIE]['secure'])
        self.assertEqual(self.staff.cookies[COOKIE]['path'],self.base)
        open_url=self.api+'users/'+str(self.user.pk)+'/recovery'
        self.assertEqual(post(self.staff,open_url,{}).status_code,400)
        self.assertEqual(post(self.staff,open_url,{'password':'wrong'}).status_code,400)
        self.assertFalse(RecoveryCase.objects.exists())
        self.assertEqual(post(self.staff,self.api+'settings/revoke',{'password':'wrong'}).status_code,400)
