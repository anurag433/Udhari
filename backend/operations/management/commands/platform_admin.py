import getpass
import re
import sys
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import CommonPasswordValidator, NumericPasswordValidator
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from operations.credentials import new_seed, valid_step, vault
from operations.models import OperatorSession, PlatformOperator, SecurityEvent

class Command(BaseCommand):
    help='Manage dedicated platform operators at a trusted local terminal.'
    def add_arguments(self,parser):
        parser.add_argument('action',choices=['location','create','password','totp','disable','restore'])
        parser.add_argument('username',nargs='?')
    def handle(self,action,username=None,**options):
        if action=='location':
            self.stdout.write(settings.OPERATOR_BASE+'sign-in')
            return
        if not username or not re.fullmatch(r'[a-z0-9_.]{3,40}',username):
            raise CommandError('Use a lowercase operator username of 3–40 characters.')
        if not sys.stdin.isatty():raise CommandError('Use an interactive trusted terminal.')
        encoded=encrypted=step=None
        if action in ('create','password','restore'):
            pwd = getpass.getpass('Operator password (6-10 characters): ')
            if not 6 <= len(pwd) <= 10:
                raise CommandError('Use an operator password of 6-10 characters.')
            if pwd != getpass.getpass('Confirm password: ') or username in pwd.casefold():
                raise CommandError('Password confirmation or similarity check failed.')
            try:
                CommonPasswordValidator().validate(pwd)
                NumericPasswordValidator().validate(pwd)
            except ValidationError:
                raise CommandError('Choose a less predictable password.')
            encoded=make_password(pwd)
        if action in ('create','totp','restore'):
            seed=new_seed()
            self.stdout.write('Enroll Udhari Operations in your authenticator using this manual setup key (time based, six digits, 30 seconds):')
            self.stdout.write(seed)
            step=valid_step(seed,getpass.getpass('Current authenticator code: '))
            if step is None:raise CommandError('Enrollment code did not verify.')
            encrypted=vault().encrypt(seed.encode()).decode()
        with transaction.atomic():
            op=PlatformOperator.objects.select_for_update(no_key=True).filter(username=username).first()
            if action=='create':
                if op:raise CommandError('Operator already exists.')
                op=PlatformOperator(username=username)
            elif not op:raise CommandError('Unknown operator.')
            if encoded:op.password_hash=encoded
            if encrypted:op.encrypted_totp,op.last_step=encrypted,step
            if action=='disable':op.active=False
            if action=='restore':op.active=True
            op.save()
            OperatorSession.objects.filter(operator=op,revoked=False).update(revoked=True)
            SecurityEvent.objects.create(operator=op,action='console_'+action,success=True)
        self.stdout.write('Operator updated. Use the next authenticator code to sign in.')
