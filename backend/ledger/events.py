"""Database-side filtering and pagination shared by the timeline and downloads."""
from django.db.models import Case, When, Value, F, Q, Sum, Subquery, OuterRef, IntegerField, CharField, BooleanField, Exists
from django.db.models.functions import Coalesce
from .common import day, require, uid
from .groups import visible
from .models import Repayment, Share
COLUMNS = ('event_id', 'event_type', 'expense_ref', 'group_ref', 'event_date', 'recorded', 'heading', 'category_name', 'payer_name', 'payer_ref', 'paise', 'state', 'debtor_name', 'deleted')
NAMES = ('id', 'type', 'expense_id', 'group_id', 'date', 'created_at', 'title', 'category', 'payer', 'payer_membership_id', 'amount_paise', 'status', 'debtor', 'deleted')

def total(subquery, group_field, field):
    return Coalesce(
        Subquery(subquery.order_by().values(group_field).annotate(value=Sum(field)).values('value')[:1]),
        0,
        output_field=IntegerField(),
    )

def history(member, params, repayments_only=False, personal_pending=False, include_deleted=True):
    eligible = visible(member, deleted=include_deleted)
    if params.get('payer'):
        eligible = eligible.filter(payer_id=uid(params['payer']))
    if params.get('category'):
        eligible = eligible.filter(category=params['category'])
    expenses = eligible
    payments = Repayment.objects.filter(share__expense__in=eligible)
    shares = Share.objects.filter(expense_id=OuterRef('pk'), version=OuterRef('version'))
    due = total(shares.exclude(member_id=OuterRef('payer_id')), 'expense_id', 'amount_paise')
    paid = total(Repayment.objects.filter(share__expense_id=OuterRef('pk'), status='confirmed'), 'share__expense_id', 'amount_paise')
    expenses = expenses.annotate(
        _due=due,
        _paid=paid,
        state=Case(
            When(deleted_at__isnull=False, then=Value('deleted')),
            When(_due=F('_paid'), then=Value('settled')),
            When(_paid__gt=0, then=Value('partial')),
            default=Value('unpaid'),
            output_field=CharField(),
        ),
    )
    if params.get('participant'):
        person = uid(params['participant'])
        revision = Case(When(deleted_at__isnull=False, then=F('version') - 1), default=F('version'), output_field=IntegerField())
        expenses = expenses.annotate(_revision=revision).filter(Exists(Share.objects.filter(expense_id=OuterRef('pk'), version=OuterRef('_revision'), member_id=person)))
        payments = payments.filter(share__member_id=person)
    start = day(params['from']) if params.get('from') else None
    end = day(params['to']) if params.get('to') else None
    require(not start or not end or start <= end, 'The end date must follow the start date.')
    for bound, date in [('gte', start), ('lte', end)]:
        if date:
            expenses = expenses.filter(**{'expense_date__' + bound: date})
            payments = payments.filter(**{'paid_date__' + bound: date})
    if params.get('q'):
        term = params['q']
        expenses = expenses.filter(Q(title__icontains=term) | Q(payer__user__full_name__icontains=term))
        payments = payments.filter(Q(share__expense__title__icontains=term) | Q(share__expense__payer__user__full_name__icontains=term) | Q(share__member__user__full_name__icontains=term))
    if params.get('status'):
        expenses = expenses.filter(state=params['status'])
        payments = payments.filter(status=params['status'])
    if personal_pending:
        payments = payments.filter(Q(share__member=member) | Q(share__expense__payer=member), status='pending')

    def removed(field):
        return Case(When(**{field + '__isnull': False}, then=Value(True)), default=Value(False), output_field=BooleanField())
    e = expenses.annotate(
        event_id=F('id'),
        event_type=Value('expense'),
        expense_ref=F('id'),
        group_ref=F('group_id'),
        event_date=F('expense_date'),
        recorded=F('created_at'),
        heading=F('title'),
        category_name=F('category'),
        payer_name=F('payer__user__full_name'),
        payer_ref=F('payer_id'),
        paise=F('amount_paise'),
        debtor_name=Value(''),
        deleted=removed('deleted_at'),
    ).values_list(*COLUMNS)
    p = payments.annotate(
        event_id=F('id'),
        event_type=Value('repayment'),
        expense_ref=F('share__expense_id'),
        group_ref=F('share__expense__group_id'),
        event_date=F('paid_date'),
        recorded=F('created_at'),
        heading=F('share__expense__title'),
        category_name=F('share__expense__category'),
        payer_name=F('share__expense__payer__user__full_name'),
        payer_ref=F('share__expense__payer_id'),
        paise=F('amount_paise'),
        state=F('status'),
        debtor_name=F('share__member__user__full_name'),
        deleted=removed('share__expense__deleted_at'),
    ).values_list(*COLUMNS)
    qs = p if repayments_only or personal_pending else e.union(p, all=True)
    prefix = '' if params.get('sort') == 'oldest' else '-'
    return qs.order_by(*(prefix + k for k in ['event_date', 'recorded', 'event_id']))

def event(row):
    data = dict(zip(NAMES, row))
    for key in ['id', 'expense_id', 'group_id', 'payer_membership_id']:
        data[key] = str(data[key])
    for key in ['date', 'created_at']:
        data[key] = data[key].isoformat()
    return data
