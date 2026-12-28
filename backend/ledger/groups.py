from functools import lru_cache
import secrets
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from .common import current, digest, permit, require, string, uid
from .models import Audit, Circle, Expense, Member, Share

def log(member, action, entity, **snapshot):
    Audit.objects.create(group_id=member.group_id, actor_id=member.user_id, action=action, entity=entity, snapshot=snapshot)

@lru_cache(maxsize=4)
def _cipher(key):
    return Fernet(key)

def codes():
    code = ''.join((secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(12)))
    return {
        'code_hash': digest('invite:' + code),
        'encrypted_code': _cipher(settings.INVITE_KEY).encrypt(code.encode()).decode(),
    }

def membership(user, group, lock=False):
    groups = Circle.objects.select_for_update() if lock else Circle.objects
    circle = get_object_or_404(groups, pk=group, archived_at=None)
    return get_object_or_404(Member.objects.select_related('group', 'user'), group=circle, user=user, left_at=None)

def visible(member, deleted=False):
    qs = Expense.objects.filter(
        group_id=member.group_id,
        created_at__gte=member.created_at,
        expense_date__gte=timezone.localdate(member.created_at),
    )
    return qs if deleted else qs.filter(deleted_at=None)

def active(member):
    return Member.objects.filter(group_id=member.group_id, left_at=None).select_related('user').order_by('created_at', 'id')

def summary(member):
    g = member.group
    member_count = getattr(member, 'active_member_count', None)
    if member_count is None:
        member_count = g.members.filter(left_at=None).count()
    return {
        'id': str(g.id),
        'name': g.name,
        'description': g.description,
        'role': member.role,
        'member_id': str(member.id),
        'joined_at': member.created_at,
        'created_at': g.created_at,
        'member_count': member_count,
        'invite_code': _cipher(settings.INVITE_KEY).decrypt(g.encrypted_code.encode()).decode(),
    }

@transaction.atomic
def create(user, data):
    g = Circle.objects.create(name=string(data, 'name', 80), description=string(data, 'description', 1000, True), **codes())
    m = Member.objects.create(user=user, group=g, role='owner')
    log(m, 'group_created', g.id)
    return summary(m)

@transaction.atomic
def join(user, data):
    g = get_object_or_404(
        Circle.objects.select_for_update(),
        code_hash=digest('invite:' + string(data, 'code', 12).upper()),
        archived_at=None,
    )
    existing = g.members.filter(user=user, left_at=None).first()
    if existing:
        return summary(existing)
    current(g.members.filter(left_at=None).count() < 50, 'This group has reached 50 active members.')
    member = Member.objects.create(user=user, group=g)
    log(member, 'joined', member.id)
    return summary(member)

def cleared(target):
    shares = Share.objects.filter(expense__group_id=target.group_id, expense__deleted_at=None, version=F('expense__version')).exclude(
        member=F('expense__payer'),
    ).filter(Q(member=target) | Q(expense__payer=target))
    for share in shares.annotate(received=Sum('payments__amount_paise', filter=Q(payments__status='confirmed'))):
        current(share.amount_paise == (share.received or 0), 'Clear all incoming and outgoing dues first.')
    current(not shares.filter(payments__status='pending').exists(), 'Resolve pending requests first.')

def manage(m, action, data, target_id=None):
    g = m.group
    if action == 'leave':
        target = m
    else:
        permit(m.role in ('owner', 'admin'))
        target = get_object_or_404(active(m), pk=uid(target_id)) if target_id else m
    if action == 'rename':
        g.name = string(data, 'name', 80)
        g.description = string(data, 'description', 1000, True)
        g.save()
    elif action == 'rotate-code':
        for k, v in codes().items():
            setattr(g, k, v)
        g.save()
    elif action in ('leave', 'remove', 'archive'):
        if action == 'archive':
            permit(m.role == 'owner')
            current(active(m).count() == 1, 'Only a sole remaining owner may archive.')
        else:
            permit(target.role != 'owner' and (target.role != 'admin' or m.role == 'owner' or target == m))
        cleared(target)
        target.left_at = timezone.now()
        target.save()
        if action == 'archive':
            g.archived_at = target.left_at
            g.save()
    elif action in ('role', 'transfer-owner'):
        permit(m.role == 'owner' and target != m)
        if action == 'transfer-owner':
            m.role = 'admin'
            m.save()
            target.role = 'owner'
        else:
            require(data.get('role') in ('admin', 'member'), 'Invalid role.')
            target.role = data['role']
        target.save()
    log(m, action, target.id)
    return {'updated': True}
