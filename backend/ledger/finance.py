from datetime import timedelta
from django.shortcuts import get_object_or_404
from django.utils import timezone
from .common import require, permit, current, day, uid, string, integer
from .groups import active, visible, log
from .models import Expense, Share, Repayment, Notice
from .money import allocate
CATEGORIES = ('food', 'rent', 'grocery', 'electricity', 'travel', 'other')

def notify(expense, member_ids, action, message, eligible=None):
    if eligible is not None:
        members = [
            eligible[mid]
            for mid in set(member_ids)
            if mid in eligible and eligible[mid].created_at <= expense.created_at
        ]
    else:
        members = expense.group.members.filter(
            pk__in=set(member_ids),
            left_at=None,
            created_at__lte=expense.created_at,
            created_at__date__lte=expense.expense_date,
        )
    Notice.objects.bulk_create([Notice(expense=expense, member=m, action=action, message=message[:220]) for m in members])

def payment_event(actor, r, status, reason=''):
    r.status = status
    r.reviewer_id = actor.user_id
    r.reviewed_at = timezone.now()
    r.reason = reason
    r.save()
    e = r.share.expense
    notify(e, [e.payer_id, r.share.member_id], status, f'Repayment {status} · {e.title}')
    log(actor, 'repayment_' + status, r.id, share_id=str(r.share_id), amount_paise=r.amount_paise, reason=reason)

def revise(actor, data, expense_id=None, delete=False, preview=False):
    e = get_object_or_404(visible(actor), pk=expense_id) if expense_id else None
    affected = set()
    if e:
        permit(e.payer_id == actor.id)
        current(e.version == data.get('version'), 'This expense changed. Refresh before continuing.')
        current(not Repayment.objects.filter(share__expense=e, status='confirmed').exists(), 'A confirmed repayment locks this expense.')
        affected = set(e.shares.filter(version=e.version).values_list('member_id', flat=True))
    if not delete:
        date = day(data.get('expense_date', timezone.localdate().isoformat()))
        require(max(timezone.localdate(actor.created_at), timezone.localdate(actor.group.created_at)) <= date <= timezone.localdate(), 'Choose a date during your membership through today.')
        members = active(actor).filter(created_at__date__lte=date)
        if e:
            members = members.filter(created_at__lte=e.created_at)
        eligible = {m.id: m for m in members}
        payer = uid(data.get('payer_membership_id', e.payer_id if e else actor.id))
        require(payer in eligible and (not e or payer == e.payer_id), 'Choose an eligible payer. The original payer is permanent.')
        total = integer(data.get('amount_paise'))
        method = data.get('split_method')
        require(isinstance(method, str), 'Choose a split method.')
        rows = data.get('participants')
        require(isinstance(rows, list) and 1 <= len(rows) <= 50, 'Select one to fifty participants.')
        inputs = {}
        for row in rows:
            require(isinstance(row, dict), 'Invalid participant.')
            key = uid(row.get('membership_id'))
            require(key in eligible and key not in inputs, 'Select each eligible member once.')
            field = {'exact': 'amount_paise', 'percentage': 'percent_bps', 'shares': 'weight'}.get(method) if isinstance(method, str) else None
            inputs[key] = row.get(field) if field else 1
        shares = allocate(total, method, inputs)
        require(method != 'equal' or set(inputs) == set(eligible), 'Equal splits include all eligible members. Choose selected members for a subset.')
        fields = dict(
            title=string(data, 'title', 120),
            description=string(data, 'description', 1000, True),
            expense_date=date,
            amount_paise=total,
            category=data.get('category'),
            split_method=method,
        )
        require(fields['category'] in CATEGORIES, 'Choose a valid category.')
        if preview:
            return {
                'payer': eligible[payer].user.full_name,
                'amount_paise': total,
                'shares': [{'member_id': str(k), 'name': eligible[k].user.full_name, 'amount_paise': v} for k, v in shares.items()],
            }
    if e:
        for r in Repayment.objects.filter(share__expense=e, status='pending').select_related('share__expense'):
            payment_event(actor, r, 'canceled', 'Expense changed.')
        e.version += 1
    if delete:
        e.deleted_at = timezone.now()
        e.save()
        action = 'deleted'
    else:
        action = 'updated' if e else 'created'
        if not e:
            e = Expense(group_id=actor.group_id, payer_id=payer, creator_id=actor.user_id)
        for key, value in fields.items():
            setattr(e, key, value)
        e.save()
        Share.objects.bulk_create([Share(expense=e, member_id=k, version=e.version, amount_paise=v, split_input=inputs[k]) for k, v in shares.items()])
        affected.update(inputs)
    notify(e, affected | {e.payer_id, actor.id}, 'expense_' + action, f'Expense {action} · {e.title}', eligible=None if delete else eligible)
    log(
        actor,
        'expense_' + action,
        e.id,
        version=e.version,
        title=e.title,
        amount_paise=e.amount_paise,
        category=e.category,
        description=e.description,
        expense_date=e.expense_date.isoformat(),
        payer_id=str(e.payer_id),
        split_method=e.split_method,
    )
    return {'id': str(e.id), 'version': e.version}

def outstanding(share):
    return share.amount_paise - sum((p.amount_paise for p in share.payments.all() if p.status == 'confirmed'))

def original_share(actor, id):
    s = get_object_or_404(Share.objects.select_related('expense'), pk=uid(id), expense__in=visible(actor))
    current(s.version == s.expense.version, 'Refresh to use the current expense version.')
    require(s.member_id != s.expense.payer_id, "A payer's own share has no obligation.")
    return s

def receipt(actor, data):
    s = original_share(actor, data.get('share_id'))
    current(data.get('version') == s.version, 'Expense changed. Refresh to continue.')
    mode = data.get('mode')
    require(mode in ('request', 'direct'), 'Choose request or direct receipt.')
    permit(actor.id == (s.member_id if mode == 'request' else s.expense.payer_id))
    amount = integer(data.get('amount_paise'))
    remaining = outstanding(s)
    current(amount <= remaining, 'The amount exceeds the remaining due.')
    date = day(data.get('paid_date', timezone.localdate().isoformat()))
    require(s.expense.expense_date <= date <= timezone.localdate(), 'Payment date must fall between the expense date and today.')
    pending = s.payments.filter(status='pending').first()
    if mode == 'request':
        current(not pending, 'A request is already pending.')
    elif pending:
        current(pending.amount_paise != amount, 'Review and confirm the matching pending request.')
        if pending.amount_paise > remaining - amount:
            payment_event(actor, pending, 'canceled', 'Direct receipt reduced the amount due.')
    r = Repayment.objects.create(
        share=s,
        amount_paise=amount,
        paid_date=date,
        actor_id=actor.user_id,
        note=string(data, 'note', 1000, True),
        status='pending',
    )
    if mode == 'direct':
        payment_event(actor, r, 'confirmed')
    else:
        notify(s.expense, [s.expense.payer_id], 'pending', f'Repayment requested · {s.expense.title}')
        log(actor, 'repayment_requested', r.id, share_id=str(s.id), amount_paise=amount)
    return {'id': str(r.id), 'status': r.status}

def decide(actor, rid, action, data):
    r = get_object_or_404(Repayment.objects.select_related('share__expense'), pk=rid, share__expense__in=visible(actor))
    permit(actor.id == (r.share.member_id if action == 'cancel' else r.share.expense.payer_id))
    current(r.status == 'pending' and r.share.version == r.share.expense.version == data.get('version'), 'Request is no longer current.')
    if action == 'confirm':
        current(r.amount_paise <= outstanding(r.share), 'The request exceeds the remaining due.')
    payment_event(actor, r, {'cancel': 'canceled', 'reject': 'rejected', 'confirm': 'confirmed'}[action], string(data, 'reason', 500, True))
    return {'id': str(r.id), 'status': r.status}

def remind(actor, data):
    s = original_share(actor, data.get('share_id'))
    permit(actor.id == s.expense.payer_id)
    current(outstanding(s) > 0, 'This share is settled.')
    recent = Notice.objects.filter(member_id=s.member_id, action='reminder', created_at__gt=timezone.now() - timedelta(days=1))
    current(not recent.exists(), 'A reminder was sent to this member within the last 24 hours.')
    notify(s.expense, [s.member_id], 'reminder', f'Payment reminder · {s.expense.title}')
    log(actor, 'reminder', s.id)
    return {'sent': True}
