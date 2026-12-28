from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from ledger.models import Audit, Member, Notice, Repayment, User
from ledger.tests.test_api import send

class MembershipDates(TransactionTestCase):

    def setUp(self):
        self.users = [User.objects.create(username=f'user{i}', full_name=name) for i, name in enumerate(['A', 'B', 'C'])]
        self.clients = [APIClient() for _ in self.users]
        for c, u in zip(self.clients, self.users):
            c.force_login(u)
        self.g = send(self.clients[0], 'groups', {'name': 'Travel'}).json()
        self.path = 'groups/' + self.g['id']
        self.a = self.g['member_id']
        self.b = send(self.clients[1], 'groups/join', {'code': self.g['invite_code']}).json()['member_id']

    def expense(self, payer, debtor, date=None):
        return {
            'title': 'Ticket',
            'amount_paise': 12345,
            'payer_membership_id': payer,
            'participants': [{'membership_id': debtor}],
            'split_method': 'selected',
            'category': 'travel',
            'expense_date': date or timezone.localdate().isoformat(),
        }

    def test_mutual_dues_and_empty_net(self):
        for payer, debtor in [(self.a, self.b), (self.b, self.a)]:
            self.assertEqual(send(self.clients[0], self.path + '/expenses', self.expense(payer, debtor)).status_code, 201)
        net = send(self.clients[0], self.path + '/balances?view=simplified', method='get').json()
        self.assertEqual(net['simplified'], [])
        self.assertNotIn('original', net)
        self.assertEqual(send(self.clients[1], self.path + '/leave', {}).status_code, 409)
        self.assertEqual(send(self.clients[1], 'dashboard', method='get').json()['net'], 0)

    def test_backdated_visibility_every_read(self):
        m = Member.objects.get(pk=self.a)
        earlier = timezone.now() - timedelta(days=5)
        m.group.created_at = earlier
        m.group.save()
        Member.objects.filter(id__in=[self.a, self.b]).update(created_at=earlier)
        newcomer = send(self.clients[2], 'groups/join', {'code': self.g['invite_code']}).json()['member_id']
        when = (timezone.localdate() - timedelta(days=1)).isoformat()
        bad = send(self.clients[0], self.path + '/expenses', self.expense(self.a, newcomer, when))
        self.assertEqual(bad.status_code, 400)
        e = send(self.clients[0], self.path + '/expenses', self.expense(self.a, self.b, when))
        self.assertEqual(e.status_code, 201)
        for route in ['expenses', 'repayments', 'history']:
            self.assertEqual(send(self.clients[2], self.path + '/' + route, method='get').json()['count'], 0)
        self.assertEqual(send(self.clients[2], 'dashboard', method='get').json()['activity'], [])
        self.assertEqual(send(self.clients[2], 'notifications', method='get').json()['count'], 0)

    def test_conflicting_retry_and_cross_group(self):
        import uuid
        key = str(uuid.uuid4())
        data = self.expense(self.a, self.b)
        e = send(self.clients[0], self.path + '/expenses', data, key=key)
        self.assertEqual(e.status_code, 201)
        self.assertEqual(send(self.clients[0], self.path + '/expenses', {**data, 'title': 'Other'}, key=key).status_code, 409)
        detail = send(self.clients[0], self.path + '/expenses/' + e.json()['id'], method='get').json()
        other = send(self.clients[0], 'groups', {'name': 'Other'}).json()
        body = {'share_id': detail['shares'][0]['id'], 'mode': 'direct', 'version': 1, 'amount_paise': 1}
        self.assertEqual(send(self.clients[0], 'groups/' + other['id'] + '/repayments', body).status_code, 404)
        self.assertEqual(send(self.clients[2], self.path + '/export', method='get').status_code, 404)

    def test_date_limits_and_invalidated_request(self):
        e = send(self.clients[0], self.path + '/expenses', self.expense(self.a, self.b)).json()
        d = send(self.clients[0], self.path + '/expenses/' + e['id'], method='get').json()
        body = {'share_id': d['shares'][0]['id'], 'mode': 'request', 'amount_paise': 12000, 'version': 1}
        for date in ['2020-01-01', '2100-01-01', 'bad']:
            self.assertEqual(send(self.clients[1], self.path + '/repayments', {**body, 'paid_date': date}).status_code, 400)
        req = send(self.clients[1], self.path + '/repayments', body).json()
        self.assertEqual(send(self.clients[0], self.path + '/repayments', {**body, 'mode': 'direct', 'amount_paise': 600}).status_code, 201)
        self.assertEqual(Repayment.objects.get(pk=req['id']).status, 'canceled')
        self.assertEqual(send(self.clients[0], self.path + '/repayments/' + req['id'] + '/confirm', {'version': 1}).status_code, 409)

    def test_schema_and_validation_and_throttle(self):
        anon = APIClient()
        self.assertEqual(anon.get('/api/v1/groups').status_code, 401)
        self.assertEqual(anon.get('/api/openapi.json').json()['openapi'], '3.0.3')
        self.assertEqual(anon.get('/api/docs/').status_code, 200)
        self.assertEqual(self.clients[0].post('/api/v1/groups', [], format='json').status_code, 400)
        for _ in range(10):
            self.assertEqual(send(anon, 'auth/recover/start', {'username': 'missing'}).status_code, 200)
        self.assertEqual(send(anon, 'auth/recover/start', {'username': 'missing'}).status_code, 429)

    def test_pages_exports_and_historical_participant_filter(self):
        for index in range(26):
            data = {**self.expense(self.a, self.b), 'title': f'Bus ticket {index:02}'}
            response = send(self.clients[0], self.path + '/expenses', data)
            self.assertEqual(response.status_code, 201)
        query = '?category=travel&participant=' + self.b + '&q=Bus&sort=oldest'
        first = send(self.clients[1], self.path + '/history' + query, method='get').json()
        last = send(self.clients[1], self.path + '/history' + query + '&page=2', method='get').json()
        self.assertEqual((first['count'],len(first['results']),len(last['results'])),(26,25,1))
        self.assertEqual(last['results'][0]['title'],'Bus ticket 25')
        second = send(self.clients[1], self.path + '/balances?page=2', method='get').json()
        self.assertEqual(len(second['original']),1)
        self.assertEqual(second['members'][self.b]['outgoing'],26*12345)
        export = send(self.clients[1], self.path + '/export' + query, method='get')
        self.assertEqual(b''.join(export.streaming_content).count(b'Bus ticket'),26)

    def test_zero_due_payer_share_and_confirmed_self_exclusion(self):
        only_payer = self.expense(self.a,self.a)
        result = send(self.clients[0],self.path+'/expenses',only_payer)
        detail = send(self.clients[0],self.path+'/expenses/'+result.json()['id'],method='get').json()
        self.assertEqual(detail['status'],'settled')
        receipt = {'share_id':detail['shares'][0]['id'],'mode':'direct','version':1,'amount_paise':1}
        self.assertEqual(send(self.clients[0],self.path+'/repayments',receipt).status_code,400)
