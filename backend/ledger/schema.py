"""Public OpenAPI contract for the same-origin ledger API."""
from django.http import JsonResponse
from django.shortcuts import render
TEXT = {'type': 'string'}
ID = {'type': 'string', 'format': 'uuid'}
DATE = {'type': 'string', 'format': 'date'}
NUMBER = {'type': 'integer', 'minimum': 1}
MONEY = {'type': 'integer', 'minimum': 1, 'maximum': 100000000, 'description': 'INR in paise'}

def obj(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required)} if required else {'type': 'object', 'properties': properties}

def array(schema):
    return {'type': 'array', 'items': schema}

def enum(*values):
    return {'type': 'string', 'enum': list(values)}

def ref(name):
    return {'$ref': '#/components/schemas/' + name}

def page(schema):
    return obj({'count': {'type': 'integer'}, 'page': NUMBER, 'results': array(schema)})
ANSWER = obj({
    'question': {'type': 'integer', 'minimum': 0, 'maximum': 5},
    'answer': {'type': 'string', 'maxLength': 200},
}, ['question', 'answer'])
USER = obj({'id': ID, 'username': TEXT, 'full_name': TEXT})
GROUP = obj({
    'id': ID,
    'name': TEXT,
    'description': TEXT,
    'invite_code': TEXT,
    'role': enum('owner', 'admin', 'member'),
    'member_id': ID,
    'member_count': NUMBER,
    'created_at': TEXT,
    'joined_at': TEXT,
})
PART = obj({
    'membership_id': ID,
    'amount_paise': MONEY,
    'weight': NUMBER,
    'percent_bps': {'type': 'integer', 'minimum': 1, 'maximum': 10000},
}, ['membership_id'])
EXP = obj({
    'title': {'type': 'string', 'maxLength': 120},
    'description': {'type': 'string', 'maxLength': 1000},
    'amount_paise': MONEY,
    'category': enum('food', 'rent', 'grocery', 'electricity', 'travel', 'other'),
    'expense_date': DATE,
    'payer_membership_id': ID,
    'split_method': enum('equal', 'selected', 'exact', 'percentage', 'shares'),
    'participants': {'type': 'array', 'minItems': 1, 'maxItems': 50, 'items': PART},
    'version': NUMBER,
}, ['title', 'amount_paise', 'category', 'split_method', 'participants'])
GNAME = obj({'name': {'type': 'string', 'minLength': 1, 'maxLength': 80}, 'description': TEXT}, ['name'])
PWD = {'type': 'string', 'minLength': 15, 'maxLength': 512, 'writeOnly': True}
AUTH = {'username': TEXT, 'password': PWD}
FILTERS = {
    'from': DATE,
    'to': DATE,
    'category': TEXT,
    'payer': ID,
    'participant': ID,
    'status': TEXT,
    'q': TEXT,
    'sort': enum('oldest', 'newest'),
}
BASEGROUP = '/groups/{g}'
BOOL = {'type':'boolean'}
PAISE = {'type':'integer','minimum':0}
STAMP = {'type':'string','format':'date-time'}
GROSS = obj({'incoming':PAISE,'outgoing':PAISE})
SHARE = obj({'id':ID,'member_id':ID,'name':TEXT,'amount_paise':MONEY,'input':NUMBER,
             'remaining':PAISE,'status':enum('payer share','unpaid','partial','settled')})
RECEIPT = obj({'id':ID,'share_id':ID,'member_id':ID,'name':TEXT,'amount_paise':MONEY,
               'paid_date':DATE,'created_at':STAMP,'status':enum('pending','confirmed','canceled','rejected'),
               'note':TEXT,'reason':TEXT})
PREVIEW = obj({'payer':TEXT,'amount_paise':MONEY,'shares':array(obj({'member_id':ID,'name':TEXT,'amount_paise':MONEY}))})
CHANGE = obj({'id':ID,'version':NUMBER})
DECISION = obj({'id':ID,'status':enum('pending','confirmed','rejected','canceled')})

def document(request):
    paths = {}

    def add(path, method, title, body=None, response=None, public=False, key=False, filters=None, created=False):
        params = [{'in': 'path', 'name': p, 'required': True, 'schema': ID} for p in ['g', 'entity', 'n'] if '{' + p + '}' in path]
        if method != 'get':
            params.append({'in': 'header', 'name': 'X-CSRFToken', 'required': True, 'schema': TEXT})
        if key:
            params.append({'in': 'header', 'name': 'Idempotency-Key', 'required': True, 'schema': ID})
        params.extend(({'in': 'query', 'name': k, 'schema': v} for k, v in (filters or {}).items()))
        op = {
            'summary': title,
            'tags': [path.split('/')[1]],
            'security': [] if public else [{'Session': []}],
            'parameters': params,
            'responses': {
                '201' if created else '200': {
                    'description': 'Success',
                    'content': {'application/json': {'schema': response or obj({'updated':BOOL})}},
                },
                'default': {
                    'description': 'Request denied or invalid',
                    'content': {'application/json': {'schema': ref('Error')}},
                },
            },
        }
        if body is not None:
            op['requestBody'] = {'required': True, 'content': {'application/json': {'schema': body}}}
        paths.setdefault(path, {})[method] = op
    add('/session', 'get', 'Initialize CSRF cookie and read account and recovery question catalog',
        response=obj({'user':{**USER,'nullable':True},'questions':array(TEXT)}),public=True)
    add(
        '/auth/register',
        'post',
        'Register, start session and return the offline recovery code once',
        obj({**AUTH, 'full_name': TEXT, 'answers': array(ANSWER)}, ['username', 'password', 'full_name', 'answers']),
        response=obj({'user':USER,'recovery_code':TEXT}),
        public=True,
        created=True,
    )
    add(
        '/auth/login',
        'post',
        'Start a new session',
        obj({'username': TEXT, 'password': TEXT}, ['username', 'password']),
        USER,
        public=True,
    )
    for action, fields in [('start', {'username': TEXT}), ('verify', {'username': TEXT, 'answers': array(ANSWER), 'recovery_code': TEXT}), ('reset', {'password': PWD})]:
        output={'start':obj({'questions':array({'type':'integer'})}),'verify':obj({'verified':BOOL}),'reset':obj({'recovery_code':TEXT})}
        add('/auth/recover/' + action, 'post', 'Account recovery ' + action, obj(fields, fields),response=output[action],public=True)
    add('/auth/password', 'post', 'Change password and revoke other sessions', obj({'current_password': TEXT, 'password': PWD}, ['current_password', 'password']))
    add('/auth/logout', 'post', 'Revoke current session',response=obj({'signed_out':BOOL}))
    add('/me', 'get', 'Read profile', response=USER)
    for suffix,fields in [('verify',{'username':TEXT,'question':ANSWER['properties']['question'],'answer':TEXT,'assistance_key':TEXT}),('reset',{'username':TEXT,'code':TEXT,'password':PWD,'confirm':PWD})]:
        add('/auth/assisted/'+suffix,'post','Assisted recovery '+suffix,obj(fields,fields),response=obj({'done':BOOL}),public=True)
    for kind in ('personal','assistance'):
        add('/me/recovery/'+kind,'post','Replace '+kind+' credential after password verification',obj({'password':TEXT},['password']),response=obj({'code':TEXT}))
    add('/me/security-alerts','get','Recent account security notifications',response=array(obj({'id':NUMBER,'message':TEXT,'created_at':STAMP})))
    add('/me', 'patch', 'Update display name', obj({'full_name': TEXT}, ['full_name']), USER)
    add('/dashboard', 'get', 'Personal gross and net totals, groups, recent activity and pending requests',
        response=obj({**GROSS['properties'],'net':{'type':'integer'},'groups':array(obj({**GROUP['properties'],**GROSS['properties']})),
                      'activity':array(ref('Event')),'pending':array(ref('Event'))}))
    add('/groups', 'post', 'Create group', GNAME, GROUP, created=True)
    add('/groups', 'get', 'List active groups', response=page(GROUP), filters={'page': NUMBER})
    add('/groups/join', 'post', 'Join by invite code', obj({'code': TEXT}, ['code']), GROUP)
    add(BASEGROUP, 'get', 'Group plus current membership', response=GROUP)
    add(BASEGROUP, 'patch', 'Update group settings', GNAME)
    add(
        BASEGROUP + '/members',
        'get',
        'Active memberships',
        response=array(obj({'id': ID, 'name': TEXT, 'username': TEXT, 'role': TEXT, 'joined_at': TEXT})),
    )
    for action in ['rotate-code', 'leave', 'archive']:
        add(BASEGROUP + '/' + action, 'post', action.replace('-', ' ').capitalize())
    add(BASEGROUP + '/transfer-owner', 'post', 'Transfer ownership', obj({'member_id': ID}, ['member_id']))
    add(BASEGROUP + '/members/{entity}', 'patch', 'Grant or revoke admin', obj({'role': enum('admin', 'member')}, ['role']))
    add(BASEGROUP + '/members/{entity}', 'delete', 'Remove a cleared member')
    add(BASEGROUP + '/expenses', 'get', 'Visible expenses', response=page(ref('Expense')), filters={'page': NUMBER})
    add(BASEGROUP + '/expenses', 'post', 'Record an expense', ref('ExpenseInput'), response=CHANGE,key=True, created=True)
    add(BASEGROUP + '/expenses/preview', 'post', 'Calculate shares without writing', obj({**EXP['properties'], 'expense_id': ID}, EXP['required']),response=PREVIEW)
    add(BASEGROUP + '/expenses/{entity}', 'get', 'Expense, allocations and receipts', response=ref('Expense'))
    version = obj({'version': NUMBER}, ['version'])
    add(
        BASEGROUP + '/expenses/{entity}',
        'patch',
        'Replace editable expense fields',
        obj(EXP['properties'], [*EXP['required'], 'version']),
        response=CHANGE,
        key=True,
    )
    add(BASEGROUP + '/expenses/{entity}', 'delete', 'Soft-delete an expense', version,response=CHANGE,key=True)
    add(
        BASEGROUP + '/balances',
        'get',
        'Original obligations, member totals and advisory simplification',
        response=obj({'members':{'type':'object','additionalProperties':GROSS},'total_expenses':PAISE,'page':NUMBER,
                      'count':PAISE,'original':array(ref('Expense')),'simplified':array(obj({'creditor':ID,'debtor':ID,'amount_paise':MONEY}))}),
        filters={'view': enum('original', 'simplified'),'page':NUMBER},
    )
    add(
        BASEGROUP + '/repayments',
        'post',
        'Submit request or directly confirm receipt',
        obj({
            'share_id': ID,
            'amount_paise': MONEY,
            'mode': enum('request', 'direct'),
            'version': NUMBER,
            'note': TEXT,
            'paid_date': DATE,
        }, ['share_id', 'amount_paise', 'mode', 'version']),
        response=DECISION,
        key=True,
        created=True,
    )
    for action in ['confirm', 'reject', 'cancel']:
        add(
            BASEGROUP + '/repayments/{entity}/' + action,
            'post',
            action.capitalize() + ' a pending request',
            obj({'version': NUMBER, 'reason': TEXT}, ['version']),
            response=DECISION,
            key=True,
        )
    for route in ['history', 'repayments']:
        add(BASEGROUP + '/' + route, 'get', 'Filtered ' + route, response=page(ref('Event')), filters={**FILTERS, 'page': NUMBER})
    add(BASEGROUP + '/reminders', 'post', 'Remind the original debtor', obj({'share_id': ID}, ['share_id']),response=obj({'sent':BOOL}))
    add(
        BASEGROUP + '/export',
        'get',
        'Download a filtered and visibility-scoped report',
        filters={**FILTERS, 'format': enum('pdf', 'csv')},
    )
    paths[BASEGROUP + '/export']['get']['responses']['200']['content'] = {mime: {'schema': {'type': 'string', 'format': 'binary'}} for mime in ['application/pdf', 'text/csv']}
    add(
        '/notifications',
        'get',
        'List current membership notifications',
        response=page(obj({'id':ID,'message':TEXT,'read_at':{**STAMP,'nullable':True},'created_at':STAMP,
                           'expense_id':ID,'member__group_id':ID,'expense__deleted_at':{**STAMP,'nullable':True}})),
        filters={'page': NUMBER},
    )
    add('/notifications/{n}', 'patch', 'Mark notification read')
    add('/notifications/read-all', 'post', 'Mark current notices read')
    schemas = {
        'ExpenseInput': EXP,
        'Expense': obj({
            'id': ID,
            'group_id': ID,
            'title': TEXT,
            'description': TEXT,
            'amount_paise': MONEY,
            'payer': TEXT,
            'payer_membership_id': ID,
            'creator': TEXT,
            'category': TEXT,
            'expense_date': DATE,
            'version': NUMBER,
            'split_method': TEXT,
            'status': TEXT,
            'created_at': STAMP,
            'shares': array(SHARE),
            'repayments': array(RECEIPT),
        }),
        'Event': obj({
            'id': ID,
            'expense_id': ID,
            'type': enum('expense', 'repayment'),
            'created_at':STAMP, 'group_id':ID, 'group':TEXT, 'category':TEXT, 'payer':TEXT,
            'payer_membership_id':ID, 'debtor':TEXT, 'deleted':BOOL,
            'date': DATE,
            'title': TEXT,
            'amount_paise': MONEY,
            'status': TEXT,
        }),
        'Error': obj({'code': TEXT, 'message': TEXT, 'field_errors': {'type': 'object'}}),
    }
    return JsonResponse({
        'openapi': '3.0.3',
        'info': {
            'title': 'Udhari ledger',
            'version': '1.0.0',
            'description': 'INR amounts are integer paise. All write identities derive from the session. Financial retries reuse the original UUID key and body.',
        },
        'servers': [{'url': '/api/v1'}],
        'components': {
            'securitySchemes': {'Session': {'type': 'apiKey', 'in': 'cookie', 'name': 'sessionid'}},
            'schemas': schemas,
        },
        'paths': paths,
    })

def docs(request):
    response = render(request, 'ledger/swagger.html')
    response['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    return response
