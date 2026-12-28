import json, secrets
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from ledger import groups, finance
from ledger.models import User, Answer, Member, Expense, Share

class Command(BaseCommand):
    help = 'Create four development accounts and a shared ledger. Write credentials to an ignored local file.'

    @transaction.atomic
    def handle(self, *args, **kwargs):
        if settings.PRODUCTION:
            raise CommandError('Development seed is disabled in production.')
        dest = settings.BASE_DIR.parent / '.local' / 'development-accounts.json'
        if User.objects.filter(username__in=['asha.dev', 'bina.dev', 'chirag.dev', 'dev.dev']).exists():
            raise CommandError('Development accounts already exist. Existing accounts are preserved.')
        creds = []
        members = []
        for name in ['Asha Shah', 'Bina Roy', 'Chirag Rao', 'Dev Paul']:
            username = name.split()[0].lower() + '.dev'
            password = secrets.token_urlsafe(24)
            code = secrets.token_urlsafe(24)
            u = User.objects.create_user(username=username, password=password, full_name=name, recovery_hash=make_password(code))
            answers = [secrets.token_urlsafe(12) for _ in range(3)]
            Answer.objects.bulk_create([Answer(user=u, question=i, digest=make_password(a)) for i, a in enumerate(answers)])
            creds.append({'username': username, 'password': password, 'recovery_code': code, 'answers': answers})
            if not members:
                g = groups.create(u, {'name': 'Cedar Flat', 'description': 'Our shared household ledger'})
            else:
                groups.join(u, {'code': g['invite_code']})
            members.append(Member.objects.get(user=u, group_id=g['id']))
        groups.manage(members[0], 'role', {'role': 'admin'}, members[2].id)
        for title, total, category, method, payer, inputs in [('Weekly groceries', 128450, 'grocery', 'equal', 0, [1, 1, 1, 1]), ('Electricity bill', 85600, 'electricity', 'shares', 1, [2, 2, 1, 1]), ('Dinner at the market', 94000, 'food', 'selected', 2, [1, 1, 1]), ('Airport cab', 72000, 'travel', 'exact', 3, [30000, 24000, 18000]), ('Pantry supplies', 19999, 'grocery', 'percentage', 1, [4000, 3000, 2000, 1000])]:
            field = {'shares': 'weight', 'exact': 'amount_paise', 'percentage': 'percent_bps'}.get(method)
            rows = [{'membership_id': str(m.id), **({field: v} if field else {})} for m, v in zip(members, inputs)]
            info = finance.revise(members[2], {
                'title': title,
                'amount_paise': total,
                'category': category,
                'split_method': method,
                'payer_membership_id': str(members[payer].id),
                'participants': rows,
            })
            if method == 'equal':
                s = Share.objects.get(expense_id=info['id'], member=members[1])
                finance.receipt(members[0], {'share_id': s.id, 'version': 1, 'mode': 'direct', 'amount_paise': 10000})
            if method == 'exact':
                s = Share.objects.get(expense_id=info['id'], member=members[0])
                finance.receipt(members[0], {'share_id': s.id, 'version': 1, 'mode': 'request', 'amount_paise': 12000})
        dest.parent.mkdir(exist_ok=True)
        dest.write_text(json.dumps(creds, indent=2))
        self.stdout.write('Development ledger created. Credentials are in .local/development-accounts.json.')
