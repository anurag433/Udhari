import uuid
from django.db import models
from django.utils import timezone
from ledger.models import User

class PlatformOperator(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=40, unique=True)
    password_hash = models.TextField()
    encrypted_totp = models.TextField()
    last_step = models.BigIntegerField(default=-1)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

class OperatorSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operator = models.ForeignKey(PlatformOperator, on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, unique=True)
    verified = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    last_seen = models.DateTimeField(default=timezone.now)
    revoked = models.BooleanField(default=False)

class AssistanceFactor(models.Model):
    user = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64)

class RecoveryCase(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    session = models.ForeignKey(OperatorSession, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()
    state = models.CharField(max_length=16, default='pending')
    failures = models.PositiveSmallIntegerField(default=0)
    browser_digest = models.CharField(max_length=64, blank=True)
    code_digest = models.CharField(max_length=64, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['user'], condition=models.Q(state__in=['pending','verified','issued']), name='one_live_assistance_case')]
        indexes = [models.Index(fields=['user','state']), models.Index(fields=['session','state'])]

class SecurityEvent(models.Model):
    operator = models.ForeignKey(PlatformOperator, null=True, on_delete=models.PROTECT)
    target = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=48, db_index=True)
    success = models.BooleanField()
    ip = models.GenericIPAddressField(null=True)
    request_id = models.UUIDField(default=uuid.uuid4)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

class AccountAlert(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.CharField(max_length=180)
    created_at = models.DateTimeField(default=timezone.now)
