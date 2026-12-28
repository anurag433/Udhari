"""Only loaded by scripts/test_portal_browser.py. The static fallback belongs to the test server."""
import mimetypes
import os
import secrets
import subprocess
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.http import FileResponse, Http404
from django.test import LiveServerTestCase, override_settings
from django.utils import timezone
from django.urls import re_path
from config.urls import urlpatterns as api_urls
from ledger.models import User
from .credentials import hash_answer,new_seed,vault
from .models import PlatformOperator,SecurityEvent,OperatorSession,RecoveryCase
from ledger.models import Answer

def web(request,path=''):
    root=(settings.BASE_DIR.parent/'client'/'dist').resolve()
    asset=(root/path).resolve()
    if not asset.is_relative_to(root) or path.startswith('api/'):raise Http404()
    if not asset.is_file():asset=root/'index.html'
    return FileResponse(asset.open('rb'),content_type=mimetypes.guess_type(str(asset))[0] or 'application/octet-stream')

urlpatterns=[*api_urls,re_path(r'^(?P<path>.*)$',web)]

@override_settings(ROOT_URLCONF='operations.browser_case')
class PortalBrowser(LiveServerTestCase):
    host='127.0.0.1'
    def test_ledger_regression(self):
        env=dict(os.environ,UDHARI_TEST_URL=self.live_server_url)
        subprocess.run(['node','qa/browser.mjs'],cwd=settings.BASE_DIR.parent/'client',env=env,check=True,timeout=420)
    def test_workflow(self):
        password=secrets.token_urlsafe(32); seed=new_seed(); answer=secrets.token_hex(16)
        op=PlatformOperator.objects.create(username='reviewer',password_hash=make_password(password),encrypted_totp=vault().encrypt(seed.encode()).decode())
        user=User.objects.create_user(username='mira',full_name='Mira Shah',password=password)
        Answer.objects.create(user=user,question=2,digest=hash_answer(answer))
        User.objects.bulk_create([User(username=f'review{i:02d}',full_name=f'Support account {i:02d}',is_active=i!=0) for i in range(23)])
        SecurityEvent.objects.bulk_create([SecurityEvent(action='console_create',success=True,operator=op) for _ in range(20)])
        previous=OperatorSession.objects.create(operator=op,digest=secrets.token_hex(32),revoked=True,verified=True,expires_at=timezone.now())
        RecoveryCase.objects.bulk_create([
            RecoveryCase(user=u,session=previous,state='expired',expires_at=timezone.now())
            for u in User.objects.filter(username__startswith='review')
        ])
        env=dict(os.environ,QA_ORIGIN=self.live_server_url,QA_ENTRY=settings.OPERATOR_BASE+'sign-in',QA_PASSWORD=password,QA_SEED=seed,QA_ANSWER=answer)
        subprocess.run(['node','qa/portal.mjs'],cwd=settings.BASE_DIR.parent/'client',env=env,check=True,timeout=200)
