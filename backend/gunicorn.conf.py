"""Production Gunicorn configuration for Linux hosts (Render, Railway, VPS)."""
import hashlib
import hmac
import logging
import os
import re

_port = os.getenv('PORT', '8000')
bind = os.getenv('GUNICORN_BIND', f'0.0.0.0:{_port}' if 'PORT' in os.environ else '127.0.0.1:8000')
workers = int(os.getenv('WEB_CONCURRENCY', '2'))
worker_class = 'gthread'
threads = int(os.getenv('GUNICORN_THREADS', '4'))
timeout = int(os.getenv('GUNICORN_TIMEOUT', '60'))
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100
forwarded_allow_ips = os.getenv('FORWARDED_ALLOW_IPS', '127.0.0.1')
accesslog = '-'
errorlog = '-'
loglevel = os.getenv('GUNICORN_LOG_LEVEL', 'info')


def _operator_prefix():
    secret = os.getenv('DJANGO_SECRET_KEY', '')
    route = os.getenv('OPERATOR_ROUTE', '').strip()
    if route and re.fullmatch(r'[A-Za-z0-9_-]{32,80}', route):
        return f'/api/{route}'
    if secret:
        derived = hmac.new(secret.encode(), b'private-entry-v1', hashlib.sha256).hexdigest()[:40]
        return f'/api/{derived}'
    return ''


class _ScrubOperatorPath(logging.Filter):
    def __init__(self):
        super().__init__()
        self._needle = _operator_prefix()

    def filter(self, record):
        if self._needle:
            msg = record.getMessage()
            if self._needle in msg:
                record.msg = msg.replace(self._needle, '/api/[private-operations]')
                record.args = ()
        return True


def post_fork(server, worker):
    scrub = _ScrubOperatorPath()
    for logger_name in ('gunicorn.access', 'gunicorn.error'):
        logging.getLogger(logger_name).addFilter(scrub)
