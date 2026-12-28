import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone

class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=80)
    recovery_hash = models.TextField()

    class Meta:
        constraints = [models.UniqueConstraint(models.functions.Lower('username'), name='username_case_unique')]

class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        abstract = True

class Answer(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    question = models.PositiveSmallIntegerField()
    digest = models.TextField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'question'], name='one_answer')]

class Grant(Record):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)

class Attempt(models.Model):
    key = models.CharField(primary_key=True, max_length=64)
    since = models.DateTimeField(default=timezone.now)
    count = models.PositiveIntegerField(default=0)

class Circle(Record):
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=1000, blank=True)
    code_hash = models.CharField(max_length=64, unique=True)
    encrypted_code = models.TextField()
    archived_at = models.DateTimeField(null=True)

class Member(Record):
    group = models.ForeignKey(Circle, on_delete=models.PROTECT, related_name='members')
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    role = models.CharField(max_length=8, default='member')
    left_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user'], condition=Q(left_at=None), name='active_member'), models.UniqueConstraint(fields=['group'], condition=Q(left_at=None, role='owner'), name='single_owner')]

class Expense(Record):
    group = models.ForeignKey(Circle, on_delete=models.PROTECT)
    payer = models.ForeignKey(Member, on_delete=models.PROTECT)
    creator = models.ForeignKey(User, on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=1000, blank=True)
    expense_date = models.DateField()
    category = models.CharField(max_length=16)
    split_method = models.CharField(max_length=16)
    amount_paise = models.PositiveIntegerField()
    version = models.PositiveIntegerField(default=1)
    deleted_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=['group', 'expense_date', 'created_at'])]
        constraints = [models.CheckConstraint(condition=Q(amount_paise__gt=0, amount_paise__lte=100000000), name='expense_amount_range')]

class Share(Record):
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, related_name='shares')
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    amount_paise = models.PositiveIntegerField()
    split_input = models.PositiveIntegerField()
    version = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['expense', 'member', 'version'], name='one_version_share'), models.CheckConstraint(condition=Q(amount_paise__gt=0), name='positive_share')]

class Repayment(Record):
    share = models.ForeignKey(Share, on_delete=models.PROTECT, related_name='payments')
    amount_paise = models.PositiveIntegerField()
    paid_date = models.DateField()
    actor = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    reviewer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+', null=True)
    reviewed_at = models.DateTimeField(null=True)
    note = models.CharField(max_length=1000, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=12)

    class Meta:
        indexes = [models.Index(fields=['share', 'status'])]
        constraints = [models.UniqueConstraint(fields=['share'], condition=Q(status='pending'), name='one_pending'), models.CheckConstraint(condition=Q(amount_paise__gt=0), name='positive_receipt')]

class Notice(Record):
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    message = models.CharField(max_length=220)
    read_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=['member', 'read_at'])]

class Audit(Record):
    group = models.ForeignKey(Circle, on_delete=models.PROTECT)
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    entity = models.UUIDField()
    action = models.CharField(max_length=40)
    snapshot = models.JSONField(default=dict)

class Replay(Record):
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    group = models.ForeignKey(Circle, on_delete=models.PROTECT)
    key = models.UUIDField()
    digest = models.CharField(max_length=64)
    result = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor', 'group', 'key'], name='unique_retry')]
