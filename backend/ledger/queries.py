from collections import defaultdict
from django.db.models import BooleanField, CharField, Count, F, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from .common import require
from .events import event, history
from .groups import summary, visible
from .models import Member, Notice, Repayment, Share
from .money import simplify


def _confirmed_subquery():
    return Coalesce(
        Subquery(
            Repayment.objects.filter(share_id=OuterRef('pk'), status='confirmed')
            .order_by()
            .values('share_id')
            .annotate(total=Sum('amount_paise'))
            .values('total')[:1]
        ),
        0,
        output_field=IntegerField(),
    )


def _expense_dict(e, shares, payments_by_share):
    rows, payments = ([], [])
    target_version = e['version'] - (1 if e['deleted_at'] else 0)
    for s in shares:
        receipts = payments_by_share.get(s['id'], ())
        paid = sum((p['amount_paise'] for p in receipts if p['status'] == 'confirmed'))
        for p in receipts:
            payments.append({
                'id': str(p['id']),
                'share_id': str(s['id']),
                'member_id': str(s['member_id']),
                'name': s['member__user__full_name'],
                'status': p['status'],
                'paid_date': p['paid_date'].isoformat(),
                'amount_paise': p['amount_paise'],
                'note': p['note'],
                'reason': p['reason'],
                'created_at': p['created_at'].isoformat(),
            })
        if s['version'] == target_version:
            own = s['member_id'] == e['payer_id']
            due = 0 if own else s['amount_paise'] - paid
            rows.append({
                'id': str(s['id']),
                'member_id': str(s['member_id']),
                'name': s['member__user__full_name'],
                'amount_paise': s['amount_paise'],
                'input': s['split_input'],
                'remaining': due,
                'status': 'payer share' if own else 'settled' if not due else 'partial' if paid else 'unpaid',
            })
    due = sum((r['remaining'] for r in rows))
    return {
        'id': str(e['id']),
        'title': e['title'],
        'group_id': str(e['group_id']),
        'payer': e['payer__user__full_name'],
        'payer_membership_id': str(e['payer_id']),
        'creator': e['creator__full_name'],
        'category': e['category'],
        'amount_paise': e['amount_paise'],
        'description': e['description'],
        'split_method': e['split_method'],
        'version': e['version'],
        'expense_date': e['expense_date'].isoformat(),
        'created_at': e['created_at'].isoformat(),
        'status': 'deleted' if e['deleted_at'] else 'settled' if not due else 'partial' if any((p['status'] == 'confirmed' for p in payments)) else 'unpaid',
        'shares': rows,
        'repayments': sorted(payments, key=lambda p: p['created_at'], reverse=True),
    }


def expenses(m, deleted=False):
    return (
        visible(m, deleted)
        .select_related('payer__user', 'creator')
        .prefetch_related(
            Prefetch('shares', queryset=Share.objects.select_related('member__user').prefetch_related('payments').order_by('member_id'))
        )
        .order_by('-expense_date', '-created_at')
    )


def detail(e):
    shares = []
    payments_by_share = {}
    for s in e.shares.all():
        shares.append({
            'id': s.id,
            'member_id': s.member_id,
            'member__user__full_name': s.member.user.full_name,
            'amount_paise': s.amount_paise,
            'split_input': s.split_input,
            'version': s.version,
        })
        payments_by_share[s.id] = [
            {
                'id': p.id,
                'status': p.status,
                'paid_date': p.paid_date,
                'amount_paise': p.amount_paise,
                'note': p.note,
                'reason': p.reason,
                'created_at': p.created_at,
            }
            for p in s.payments.all()
        ]
    return _expense_dict(
        {
            'id': e.id,
            'title': e.title,
            'group_id': e.group_id,
            'payer_id': e.payer_id,
            'payer__user__full_name': e.payer.user.full_name,
            'creator__full_name': e.creator.full_name,
            'category': e.category,
            'amount_paise': e.amount_paise,
            'description': e.description,
            'split_method': e.split_method,
            'version': e.version,
            'expense_date': e.expense_date,
            'created_at': e.created_at,
            'deleted_at': e.deleted_at,
        },
        shares,
        payments_by_share,
    )


def _page_number(params):
    try:
        n = int(params.get('page', 1))
    except (TypeError, ValueError):
        n = 0
    require(0 < n < 10000000, 'Invalid page.')
    return n


def expense_page(m, params, deleted=False):
    n = _page_number(params)
    base = visible(m, deleted).order_by('-expense_date', '-created_at')
    count = base.count()
    expense_rows = list(
        base.values(
            'id', 'title', 'group_id', 'payer_id', 'payer__user__full_name',
            'creator__full_name', 'category', 'amount_paise', 'description',
            'split_method', 'version', 'expense_date', 'created_at', 'deleted_at',
        )[(n - 1) * 25:n * 25]
    )
    if not expense_rows:
        return {'count': count, 'page': n, 'results': []}
    expense_ids = [row['id'] for row in expense_rows]
    share_rows = list(
        Share.objects.filter(expense_id__in=expense_ids)
        .order_by('member_id')
        .values('id', 'expense_id', 'member_id', 'member__user__full_name', 'amount_paise', 'split_input', 'version')
    )
    shares_by_expense = defaultdict(list)
    share_ids = []
    for s in share_rows:
        shares_by_expense[s['expense_id']].append(s)
        share_ids.append(s['id'])
    payments_by_share = defaultdict(list)
    if share_ids:
        for p in Repayment.objects.filter(share_id__in=share_ids).values(
            'id', 'share_id', 'status', 'paid_date', 'amount_paise', 'note', 'reason', 'created_at'
        ):
            payments_by_share[p['share_id']].append(p)
    return {
        'count': count,
        'page': n,
        'results': [_expense_dict(row, shares_by_expense.get(row['id'], ()), payments_by_share) for row in expense_rows],
    }


def original_shares(scoped):
    shares = Share.objects.filter(expense__in=scoped, version=F('expense__version')).exclude(member=F('expense__payer'))
    return shares.values('id', 'member_id', 'expense__payer_id', 'amount_paise').annotate(
        confirmed=Sum('payments__amount_paise', filter=Q(payments__status='confirmed')),
    )


def balances(member):
    scoped = visible(member)
    rows = (
        Share.objects.filter(expense__in=scoped, version=F('expense__version'))
        .exclude(member=F('expense__payer'))
        .values('member_id', 'expense__payer_id')
        .annotate(due=Sum(F('amount_paise') - _confirmed_subquery()))
        .filter(due__gt=0)
    )
    edges = {}
    totals = defaultdict(lambda: {'incoming': 0, 'outgoing': 0})
    for row in rows:
        due = row['due'] or 0
        if due:
            debtor, creditor = (str(row['member_id']), str(row['expense__payer_id']))
            edges[debtor, creditor] = due
            totals[debtor]['outgoing'] += due
            totals[creditor]['incoming'] += due
    return {
        'members': dict(totals),
        'simplified': simplify(((d, c, v) for (d, c), v in edges.items())),
        'total_expenses': scoped.aggregate(total=Sum('amount_paise'))['total'] or 0,
    }


def page(items, params, serialize=lambda item: item):
    n = _page_number(params)
    count = len(items) if isinstance(items, list) else items.count()
    return {
        'count': count,
        'page': n,
        'results': [serialize(item) for item in items[(n - 1) * 25:n * 25]],
    }


def dashboard(user):
    groups = []
    activity = []
    pending = []
    incoming = outgoing = 0
    confirmed = _confirmed_subquery()
    members = (
        Member.objects.filter(user=user, left_at=None, group__archived_at=None)
        .select_related('group')
        .annotate(active_member_count=Count('group__members', filter=Q(group__members__left_at=None)))
        .order_by('created_at')
    )
    for m in members:
        due_expr = F('amount_paise') - confirmed
        personal = (
            Share.objects.filter(expense__in=visible(m), version=F('expense__version'))
            .exclude(member=F('expense__payer'))
            .filter(Q(member=m) | Q(expense__payer=m))
            .aggregate(
                incoming=Coalesce(Sum(due_expr, filter=Q(expense__payer=m)), 0),
                outgoing=Coalesce(Sum(due_expr, filter=Q(member=m)), 0),
            )
        )
        groups.append({**summary(m), **personal})
        incoming += personal['incoming']
        outgoing += personal['outgoing']
        recent = history(m, {}, include_deleted=False).order_by('-recorded', '-event_id')[:12]
        activity.extend(({**event(row), 'group': m.group.name} for row in recent))
        pending_rows = (
            Repayment.objects.filter(
                status='pending',
                share__expense__group_id=m.group_id,
                share__expense__deleted_at=None,
                share__expense__created_at__gte=m.created_at,
                share__expense__expense_date__gte=timezone.localdate(m.created_at),
            )
            .filter(Q(share__member=m) | Q(share__expense__payer=m))
            .order_by('-paid_date', '-created_at', '-id')
            .values_list(
                'id',
                Value('repayment', output_field=CharField()),
                'share__expense_id',
                'share__expense__group_id',
                'paid_date',
                'created_at',
                'share__expense__title',
                'share__expense__category',
                'share__expense__payer__user__full_name',
                'share__expense__payer_id',
                'amount_paise',
                'status',
                'share__member__user__full_name',
                Value(False, output_field=BooleanField()),
            )
        )
        pending.extend(({**event(row), 'group': m.group.name} for row in pending_rows))
    return {
        'groups': groups,
        'incoming': incoming,
        'outgoing': outgoing,
        'net': incoming - outgoing,
        'activity': sorted(activity, key=lambda x: x['created_at'], reverse=True)[:12],
        'pending': pending,
    }


def notices(user):
    return Notice.objects.filter(
        member__user=user,
        member__left_at=None,
        member__group__archived_at=None,
        expense__created_at__gte=F('member__created_at'),
        expense__expense_date__gte=F('member__created_at__date'),
    ).order_by('-created_at')
