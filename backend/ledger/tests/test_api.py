import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from ledger.models import User, Member, Expense, Audit, Repayment, Notice, Share
from ledger import groups

def contents(response):
    return b''.join(response.streaming_content) if response.streaming else response.content

def send(client, path, data=None, method='post', key=None):
    url = '/api/v1/' + path
    return getattr(client, method)(url, data, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4()))

class LedgerTest(TransactionTestCase):

    def setUp(self):
        self.people = [User.objects.create(username=f'flatmate{i}', full_name=n) for i, n in enumerate(['Asha', 'Bina', 'Chirag', 'Dev'])]
        self.clients = [APIClient() for _ in self.people]
        for c, u in zip(self.clients, self.people):
            c.force_login(u)
        self.group = send(self.clients[0], 'groups', {'name': 'Flat 4', 'description': 'Shared household'}).json()
        self.path = 'groups/' + self.group['id']
        self.members = [self.group['member_id']]
        for i in [1, 2]:
            self.members.append(send(self.clients[i], 'groups/join', {'code': self.group['invite_code']}).json()['member_id'])
        self.data = {
            'title': 'Groceries',
            'amount_paise': 90000,
            'category': 'grocery',
            'split_method': 'equal',
            'participants': [{'membership_id': m} for m in self.members],
            'payer_membership_id': self.members[1],
        }

    def post(self, i, path, data=None, method='post', key=None):
        return send(self.clients[i], self.path + path, data, method, key)

    def expense(self):
        r = self.post(2, '/expenses', self.data)
        self.assertEqual(r.status_code, 201, r.content)
        self.eid = r.json()['id']
        self.url = '/expenses/' + self.eid
        return self.post(0, self.url, method='get').json()

    def payment(self, share, amount=10000, mode='request'):
        return {'share_id': share['id'], 'version': 1, 'amount_paise': amount, 'mode': mode}

    def test_on_behalf_permissions_and_partial(self):
        e = self.expense()
        s = next((s for s in e['shares'] if s['member_id'] == self.members[0]))
        self.assertEqual(e['creator'], 'Chirag')
        for i in [0, 2]:
            self.assertEqual(self.post(i, self.url, {**self.data, 'version': 1}, 'patch').status_code, 403)
            self.assertEqual(self.post(i, '/repayments', self.payment(s, mode='direct')).status_code, 403)
        payload = self.payment(s)
        key = str(uuid.uuid4())
        request = self.post(0, '/repayments', payload, key=key)
        self.assertEqual(request.status_code, 201, request.content)
        self.assertEqual(self.post(0, '/repayments', payload, key=key).json(), request.json())
        self.assertEqual(self.post(0, '/repayments', payload).status_code, 409)
        self.assertEqual(self.post(1, '/repayments', {**payload, 'mode': 'direct'}).status_code, 409)
        path = '/repayments/' + request.json()['id'] + '/confirm'
        self.assertEqual(self.post(0, path, {'version': 1}).status_code, 403)
        self.assertEqual(self.post(1, path, {'version': 1}).status_code, 200)
        self.assertEqual(self.post(1, path, {'version': 1}).status_code, 409)
        self.assertEqual(self.post(1, self.url, {'version': 1}, 'delete').status_code, 409)
        self.assertEqual(self.post(1, '/repayments', self.payment(s, 20001, 'direct')).status_code, 409)
        self.assertEqual(self.post(1, '/repayments', self.payment(s, 20000, 'direct')).status_code, 201)
        self.assertEqual(send(self.clients[0], 'dashboard', method='get').json()['outgoing'], 0)
        self.assertEqual(send(self.clients[1], 'dashboard', method='get').json()['incoming'], 30000)
        self.assertTrue(Audit.objects.filter(action='repayment_confirmed').exists())

    def test_visibility_exports_notices_rotation_and_rejoin(self):
        self.expense()
        last = send(self.clients[3], 'groups/join', {'code': self.group['invite_code']}).json()['member_id']
        self.assertEqual(self.post(3, self.url, method='get').status_code, 404)
        self.assertEqual(self.post(3, '/balances', method='get').json()['total_expenses'], 0)
        self.assertEqual(send(self.clients[3], 'notifications', method='get').json()['count'], 0)
        self.assertNotIn(b'Groceries', contents(self.post(3, '/export?format=csv', method='get')))
        self.assertEqual(self.post(3, '/leave', {}).status_code, 200)
        self.assertEqual(self.post(3, '', method='get').status_code, 404)
        new = send(self.clients[3], 'groups/join', {'code': self.group['invite_code']}).json()
        self.assertNotEqual(last, new['member_id'])
        self.assertEqual(send(self.clients[3], 'groups/join', {'code': self.group['invite_code']}).json()['member_id'], new['member_id'])
        self.assertEqual(self.post(0, '/rotate-code', {}).status_code, 200)
        self.assertEqual(send(self.clients[3], 'groups/join', {'code': self.group['invite_code']}).status_code, 404)
        self.assertEqual(contents(self.post(0, '/export?format=pdf', method='get'))[:4], b'%PDF')
        self.assertNotIn(b'Groceries', contents(self.post(0, '/export?format=csv&category=rent', method='get')))

    def test_admin_transfer_and_gross_exit(self):
        self.assertEqual(self.post(0, '/members/' + self.members[2], {'role': 'admin'}, 'patch').status_code, 200)
        self.assertEqual(self.post(2, '/members/' + self.members[1], {'role': 'admin'}, 'patch').status_code, 403)
        self.expense()
        self.assertEqual(self.post(2, '/leave', {}).status_code, 409)
        self.assertEqual(self.post(0, '/members/' + self.members[2], {}, 'delete').status_code, 409)
        self.assertEqual(self.post(0, '/transfer-owner', {'member_id': self.members[2]}).status_code, 200)
        self.assertEqual(self.post(2, '/archive', {}).status_code, 409)

    def test_requests_reminders_edit_and_deletion(self):
        e = self.expense()
        s = next((s for s in e['shares'] if s['member_id'] == self.members[0]))
        self.assertEqual(self.post(0, '/reminders', {'share_id': s['id']}).status_code, 403)
        self.assertEqual(self.post(1, '/reminders', {'share_id': s['id']}).status_code, 200)
        self.assertEqual(self.post(1, '/reminders', {'share_id': s['id']}).status_code, 409)
        for verb, actor in [('cancel', 0), ('reject', 1)]:
            r = self.post(0, '/repayments', self.payment(s)).json()
            self.assertEqual(self.post(actor, '/repayments/' + r['id'] + '/' + verb, {'version': 1}).status_code, 200)
        self.post(0, '/repayments', self.payment(s))
        self.assertEqual(self.post(1, self.url, {**self.data, 'title': '=SUM(A1)', 'version': 1}, 'patch').status_code, 200)
        self.assertIn(b"'=SUM(A1)", contents(self.post(0, '/export', method='get')))
        self.assertFalse(Repayment.objects.filter(status='pending').exists())
        self.assertEqual(self.post(1, self.url, {'version': 1}, 'delete').status_code, 409)
        self.assertEqual(self.post(1, self.url, {'version': 2}, 'delete').status_code, 200)
        self.assertEqual(self.post(0, self.url, method='get').status_code, 404)
        self.assertTrue(Notice.objects.filter(action='expense_deleted').exists())

    def test_concurrent_partial_receipts(self):
        e = self.expense()
        s = next((s for s in e['shares'] if s['member_id'] != self.members[1]))
        gate = Barrier(2)

        def write(_):
            try:
                c = APIClient()
                c.force_login(self.people[1])
                gate.wait(timeout=10)
                return send(c, self.path + '/repayments', self.payment(s, 20000, 'direct')).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(write, range(2))), [201, 409])
        self.assertEqual(Repayment.objects.count(), 1)

    def test_cap_and_invalid_members(self):
        for i in range(47):
            u = User.objects.create(username=f'extra{i}')
            Member.objects.create(user=u, group_id=self.group['id'])
        self.assertEqual(send(self.clients[3], 'groups/join', {'code': self.group['invite_code']}).status_code, 409)
        self.assertEqual(self.post(0, '/expenses', {**self.data, 'payer_membership_id': str(uuid.uuid4())}).status_code, 400)
        self.assertEqual(self.post(0, '/expenses', {**self.data, 'expense_date': '2099-01-01'}).status_code, 400)

    def test_rollback(self):
        from unittest.mock import patch
        with patch('ledger.finance.notify', side_effect=RuntimeError('Interrupted transaction')):
            with self.assertRaises(RuntimeError):
                self.post(1, '/expenses', self.data)
        self.assertFalse(Expense.objects.exists())
        self.assertFalse(Share.objects.exists())

class AuthTest(TransactionTestCase):

    def test_session_and_recovery(self):
        c = APIClient(enforce_csrf_checks=True)
        c.get('/api/v1/session')
        data = {
            'username': 'Test.User',
            'full_name': 'Test Name',
            'password': 'a private phrase for tests',
            'answers': [{'question': q, 'answer': 'answer ' + str(q)} for q in [0, 2, 4]],
        }
        self.assertEqual(send(c, 'auth/register', data).status_code, 403)

        def call(client, path, body):
            return client.post('/api/v1/' + path, body, format='json', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        registered = call(c, 'auth/register', data)
        self.assertEqual(registered.status_code, 201, registered.content)
        self.assertEqual(call(c, 'auth/register', data).status_code, 400)
        other = APIClient(enforce_csrf_checks=True)
        other.get('/api/v1/session')
        self.assertEqual(call(other, 'auth/login', {'username': 'TEST.USER', 'password': 'wrong'}).status_code, 400)
        self.assertEqual(call(other, 'auth/recover/start', {'username': 'test.user'}).json()['questions'], list(range(6)))
        self.assertEqual(call(other, 'auth/recover/verify', {**data, 'recovery_code': 'incorrect'}).status_code, 400)
        self.assertEqual(call(other, 'auth/recover/verify', {**data, 'recovery_code': registered.json()['recovery_code']}).status_code, 200)
        self.assertEqual(call(other, 'auth/recover/reset', {'password': 'different private phrase'}).status_code, 200)
        self.assertEqual(c.get('/api/v1/me').status_code, 401)
        self.assertEqual(call(other, 'auth/recover/reset', {'password': 'different private phrase'}).status_code, 400)
