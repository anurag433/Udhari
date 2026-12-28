from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from operations.models import OperatorSession, RecoveryCase, SecurityEvent
from operations.recovery import LIVE
from operations.security import IDLE


class Command(BaseCommand):
    help = "Record unattended session expirations and erase expired recovery verifiers."

    def handle(self, **options):
        now = timezone.now()
        expired = Q(expires_at__lte=now) | Q(last_seen__lte=now - IDLE)
        count = 0
        while True:
            with transaction.atomic():
                batch = list(
                    OperatorSession.objects.select_for_update(no_key=True, skip_locked=True)
                    .filter(expired, revoked=False).order_by('pk')[:250]
                )
                if not batch:
                    break
                OperatorSession.objects.filter(pk__in=[s.pk for s in batch]).update(revoked=True)
                SecurityEvent.objects.bulk_create([
                    SecurityEvent(operator_id=s.operator_id, action='session_expired', success=True)
                    for s in batch
                ])
                count += len(batch)
        cases = RecoveryCase.objects.filter(state__in=LIVE, expires_at__lte=now).update(
            state='expired', browser_digest='', code_digest='', updated_at=now
        )
        self.stdout.write(f"Expired {count} sessions and {cases} recovery requests.")
