import random
import pytest
from rest_framework.exceptions import ValidationError
from ledger.money import allocate, simplify

@pytest.mark.parametrize('method,weights,expected', [('equal', [1, 1, 1], [3334, 3333, 3333]), ('selected', [1, 1], [5000, 5000]), ('exact', [4200, 5300, 500], [4200, 5300, 500]), ('percentage', [3333, 3333, 3334], [3333, 3333, 3334]), ('shares', [2, 1, 1], [5000, 2500, 2500])])
def test_splits(method, weights, expected):
    assert list(allocate(10000, method, dict(enumerate(weights))).values()) == expected

@pytest.mark.parametrize('total,method,weights', [(0, 'equal', [1]), (-1, 'equal', [1]), (1, 'selected', [1, 1]), (10000, 'percentage', [6000, 3000]), (99, 'exact', [100]), (100, 'shares', [0, 1]), (100, 'exact', [99, -1]), (1.5, 'equal', [1]), (100, 'shares', [True]), (100, 'equal', []), (1, 'unknown', [1])])
def test_rejects(total, method, weights):
    with pytest.raises(ValidationError):
        allocate(total, method, dict(enumerate(weights)))

def test_seeded_conservation_and_order_independence():
    gen = random.Random(192)
    for _ in range(600):
        weights = {i: gen.randint(1, 40) for i in range(gen.randint(1, 50))}
        total = gen.randint(100000, 100000000)
        shares = allocate(total, 'shares', weights)
        assert sum(shares.values()) == total and min(shares.values()) > 0
        assert shares == allocate(total, 'shares', dict(reversed(list(weights.items()))))

def test_simplified_chain_and_mutual():
    assert simplify([('a', 'b', 500), ('b', 'a', 300)]) == [{'debtor': 'a', 'creditor': 'b', 'amount_paise': 200}]
    assert simplify([('a', 'b', 100), ('b', 'c', 100)]) == [{'debtor': 'a', 'creditor': 'c', 'amount_paise': 100}]
    assert simplify([('a', 'b', 100), ('b', 'a', 100)]) == []
