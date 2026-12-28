from collections import defaultdict
import heapq
from .common import require, integer
METHODS = ('equal', 'selected', 'exact', 'percentage', 'shares')

def allocate(total, method, inputs):
    """Return integer allocations ordered by member ID for deterministic ties."""
    integer(total)
    require(method in METHODS and 0 < len(inputs) <= 50, 'Choose a valid method and at least one member.')
    weights = {key: integer(value) for key, value in inputs.items()}
    denominator = sum(weights.values())
    if method in ('equal', 'selected'):
        require(all((w == 1 for w in weights.values())), 'Equal splits require equal weights.')
    if method == 'exact':
        require(denominator == total, 'Exact amounts must add up to the expense.')
    if method == 'percentage':
        require(denominator == 10000, 'Percentages must total 100%.')
    divisions = {key: divmod(total * w, denominator) for key, w in weights.items()}
    parts = {key: v[0] for key, v in divisions.items()}
    order = sorted(parts, key=lambda k: (-divisions[k][1], k))
    for key in order[:total - sum(parts.values())]:
        parts[key] += 1
    require(all(parts.values()), 'Each selected member must receive at least one paisa.')
    return parts

def simplify(obligations):
    net = defaultdict(int)
    for debtor, creditor, value in obligations:
        net[debtor] -= value
        net[creditor] += value
    creditors = [(-v, k) for k, v in net.items() if v > 0]
    debtors = [(v, k) for k, v in net.items() if v < 0]
    heapq.heapify(creditors)
    heapq.heapify(debtors)
    result = []
    while creditors and debtors:
        credit, c = heapq.heappop(creditors)
        debt, d = heapq.heappop(debtors)
        amount = min(-credit, -debt)
        result.append({'debtor': d, 'creditor': c, 'amount_paise': amount})
        if credit + amount:
            heapq.heappush(creditors, (credit + amount, c))
        if debt + amount:
            heapq.heappush(debtors, (debt + amount, d))
    return result
