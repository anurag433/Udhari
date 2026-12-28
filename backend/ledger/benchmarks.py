"""Local queue-inclusive burst benchmark. Run manage.py test ledger.benchmarks."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from time import perf_counter
from threading import Barrier
from uuid import uuid4

from django.db import connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from . import groups
from .models import User


class GroupBurst(TransactionTestCase):
    def test_hundred_sessions(self):
        clients = []
        for group_number in range(2):
            group = None
            for index in range(50):
                user = User.objects.create(username=f"bench{group_number}_{index}", full_name=f"Member {index}")
                if group is None:
                    group = groups.create(user, {"name": f"Benchmark {group_number}"})
                    member = group["member_id"]
                else:
                    member = groups.join(user, {"code": group["invite_code"]})["member_id"]
                client = APIClient()
                client.force_login(user)
                clients.append((client, group["id"], member))

        def measure(write):
            def handle(entry, submitted):
                client, group_id, member = entry
                connections["default"].settings_dict["CONN_MAX_AGE"]=60
                if write:
                    response = client.post(f"/api/v1/groups/{group_id}/expenses", {
                        "title": "Shared lunch", "amount_paise": 5000, "category": "food",
                        "payer_membership_id": member, "split_method": "selected",
                        "participants": [{"membership_id": clients[49 if group_id==clients[0][1] else 99][2]}]
                    }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))
                else:
                    response = client.get("/api/v1/dashboard")
                self.assertIn(response.status_code, [200,201], response.content)
                return (perf_counter()-submitted)*1000
            barrier=Barrier(8)
            def close_worker(_):
                barrier.wait(timeout=15)
                connections.close_all()
            with ThreadPoolExecutor(max_workers=8) as workers:
                futures = [workers.submit(handle, item, perf_counter()) for item in clients]
                times = sorted(f.result() for f in futures)
                list(workers.map(close_worker,range(8)))
            print(f"{'Write' if write else 'Read'}: 100 sessions, 8 workers, "
                  f"p50={times[49]:.0f}ms, p95={times[ceil(.95*len(times))-1]:.0f}ms (includes queueing)")
        measure(True)
        measure(False)
