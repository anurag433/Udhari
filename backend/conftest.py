"""Use Django's own test DB lifecycle, including on Windows without pytest-django."""
import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
import pytest
from django.test.utils import setup_databases, teardown_databases, setup_test_environment, teardown_test_environment

@pytest.fixture(scope='session', autouse=True)
def test_database():
    setup_test_environment()
    state = setup_databases(verbosity=0, interactive=False)
    try:
        yield
    finally:
        teardown_databases(state, verbosity=0)
        teardown_test_environment()
