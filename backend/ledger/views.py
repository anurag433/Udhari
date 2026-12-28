import json
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from . import groups, finance, queries
from .accounts import limit
from .common import current, digest, require, uid
from .models import Member, Replay
from .reports import report
from .events import history, event

@api_view(['GET', 'POST'])
def circles(request):
    if request.method == 'POST':
        return Response(groups.create(request.user, request.data), status=201)
    items = (
        Member.objects.filter(user=request.user, left_at=None, group__archived_at=None)
        .select_related('group')
        .annotate(active_member_count=Count('group__members', filter=Q(group__members__left_at=None)))
        .order_by('created_at')
    )
    return Response(queries.page(items, request.query_params, groups.summary))

@api_view(['POST'])
def enter(request):
    limit('invite', str(request.user.id), 30)
    return Response(groups.join(request.user, request.data))

@api_view(['GET'])
def home(request):
    return Response(queries.dashboard(request.user))

@api_view(['GET', 'POST', 'PATCH'])
def inbox(request, n=None, all_read=False):
    qs = queries.notices(request.user)
    if request.method == 'PATCH' and n:
        get_object_or_404(qs, id=n)
        qs.filter(id=n).update(read_at=timezone.now())
    elif request.method == 'POST' and all_read:
        qs.filter(read_at=None).update(read_at=timezone.now())
    elif request.method == 'GET' and (not (n or all_read)):
        return Response(queries.page(qs.values('id', 'message', 'read_at', 'created_at', 'expense_id', 'member__group_id', 'expense__deleted_at'), request.query_params))
    else:
        require(False, 'Invalid notification action.')
    return Response({'updated': True})

def read(m, route, entity, params):
    if route == 'group':
        return groups.summary(m)
    if route == 'members':
        return [{
            'id': str(t.id),
            'name': t.user.full_name,
            'username': t.user.username,
            'role': t.role,
            'joined_at': t.created_at,
        } for t in groups.active(m)]
    if route == 'expense':
        return queries.detail(get_object_or_404(queries.expenses(m), pk=entity))
    if route == 'expenses':
        return queries.expense_page(m, params)
    if route == 'balances':
        result = queries.balances(m)
        view = params.get('view')
        require(view in (None, 'original', 'simplified'), 'Choose original or simplified balances.')
        if view != 'simplified':
            batch = queries.expense_page(m, params)
            result.update(original=batch['results'], count=batch['count'], page=batch['page'])
        if view == 'original':
            result.pop('simplified')
        return result
    items = history(m, params, repayments_only=route == 'repayments')
    if route == 'export':
        return report(m.group, (event(row) for row in items.iterator(chunk_size=500)), params)
    return queries.page(items, params, event)

def mutate(m, route, method, entity, data):
    if route in ('expenses', 'expense', 'preview'):
        if route == 'preview' and data.get('expense_id'):
            entity = uid(data['expense_id'])
        return finance.revise(m, data, entity, delete=method == 'DELETE', preview=route == 'preview')
    if route == 'repayments':
        return finance.receipt(m, data)
    if route in ('confirm', 'reject', 'cancel'):
        return finance.decide(m, entity, route, data)
    if route == 'reminders':
        return finance.remind(m, data)
    if route == 'transfer-owner':
        entity = uid(data.get('member_id'))
    action = {'group': 'rename', 'member': 'role' if method == 'PATCH' else 'remove'}.get(route, route)
    return groups.manage(m, action, data, entity)

def group_endpoint(route, methods):

    @api_view(methods)
    def endpoint(request, g, entity=None):
        if request.method == 'GET':
            m = groups.membership(request.user, g)
            result = read(m, route, entity, request.query_params)
            return result if hasattr(result, 'status_code') else Response(result)
        require(isinstance(request.data, dict), 'Expected a JSON object.')
        with transaction.atomic():
            m = groups.membership(request.user, g, True)
            financial = route in ('expenses', 'expense', 'repayments', 'confirm', 'reject', 'cancel')
            if financial:
                key = uid(request.headers.get('Idempotency-Key'))
                fingerprint = digest(json.dumps([str(m.id), request.method, route, str(entity), request.data], sort_keys=True))
                previous = Replay.objects.filter(group_id=g, actor=request.user, key=key).first()
                if previous:
                    current(previous.digest == fingerprint, 'This retry key was already used for another request.')
                    return Response(previous.result)
            result = mutate(m, route, request.method, entity, request.data)
            if financial:
                Replay.objects.create(actor=request.user, group_id=g, key=key, digest=fingerprint, result=result)
            return Response(result, status=201 if route in ('expenses', 'repayments') else 200)
    return endpoint
