"""Production readiness tests: healthcheck, DATABASE_URL, SPA routing, error handling, security logs."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from config import settings as app_settings
from config import urls as app_urls
from ledger import common


class SettingsAndDatabaseUrlTests(SimpleTestCase):
    def test_debug_disabled_and_security_defaults(self):
        self.assertFalse(settings.DEBUG)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        self.assertEqual(settings.SECURE_REFERRER_POLICY, 'same-origin')

    def test_database_url_parsing(self):
        env = {
            'DATABASE_URL': 'postgresql://udhari_user:p%40ss%2F123@db.internal:5433/udhari_prod?sslmode=require&connect_timeout=15',
        }
        with patch.dict(os.environ, env, clear=False):
            cfg = app_settings._database_config(production=True)
        self.assertEqual(cfg['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(cfg['NAME'], 'udhari_prod')
        self.assertEqual(cfg['USER'], 'udhari_user')
        self.assertEqual(cfg['PASSWORD'], 'p@ss/123')
        self.assertEqual(cfg['HOST'], 'db.internal')
        self.assertEqual(cfg['PORT'], '5433')
        self.assertEqual(cfg['CONN_MAX_AGE'], 60)
        self.assertTrue(cfg['CONN_HEALTH_CHECKS'])
        self.assertEqual(cfg['OPTIONS']['sslmode'], 'require')
        self.assertEqual(cfg['OPTIONS']['connect_timeout'], 15)

    def test_database_url_rejects_non_postgres(self):
        with patch.dict(os.environ, {'DATABASE_URL': 'sqlite:///tmp/test.db'}, clear=False):
            with self.assertRaises(ValueError):
                app_settings._database_config(production=True)


class HealthAndErrorTests(TransactionTestCase):
    def test_health_endpoints_ok_and_degraded(self):
        client = APIClient()
        for path in ('/healthz', '/api/v1/health'):
            res = client.get(path)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json(), {'status': 'ok'})
            self.assertIn('no-store', res['Cache-Control'])

        with patch('ledger.common.connection.cursor', side_effect=DatabaseError('db credentials secret')):
            res = client.get('/healthz')
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json(), {'status': 'unavailable'})
        self.assertNotIn('secret', res.content.decode())
        self.assertIn('no-store', res['Cache-Control'])

    def test_safe_api_500_and_404_responses(self):
        rf = RequestFactory()
        api_req = rf.get('/api/v1/dashboard')
        res_500 = common.server_error(api_req)
        self.assertEqual(res_500.status_code, 500)
        self.assertEqual(res_500['Content-Type'], 'application/json')
        self.assertNotIn('Traceback', res_500.content.decode())

        web_req = rf.get('/dashboard')
        web_500 = common.server_error(web_req)
        self.assertEqual(web_500.status_code, 500)
        self.assertIn('text/plain', web_500['Content-Type'])

        client = APIClient()
        missing_api = client.get('/api/v1/nonexistent-endpoint')
        self.assertEqual(missing_api.status_code, 404)
        self.assertEqual(missing_api.json()['code'], 'not_found')

    def test_spa_serving_and_boundary_isolation(self):
        rf = RequestFactory()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'assets').mkdir()
            (root / 'index.html').write_text('<!doctype html><div id="root"></div>', encoding='utf-8')
            (root / 'assets' / 'app-123.js').write_text('console.log("ok")', encoding='utf-8')
            (root / 'mark.svg').write_text('<svg/>', encoding='utf-8')

            with override_settings(SPA_DIST=root):
                root_res = app_urls._spa(rf.get('/'), '')
                self.assertEqual(root_res.status_code, 200)
                self.assertEqual(root_res['Cache-Control'], 'no-cache')
                self.assertIn("frame-ancestors 'none'", root_res['Content-Security-Policy'])
                root_res.close()

                deep_res = app_urls._spa(rf.get('/groups/abc/balances'), 'groups/abc/balances')
                self.assertEqual(deep_res.status_code, 200)
                self.assertIn('text/html', deep_res['Content-Type'])
                deep_res.close()

                asset_res = app_urls._spa(rf.get('/assets/app-123.js'), 'assets/app-123.js')
                self.assertEqual(asset_res.status_code, 200)
                self.assertIn('immutable', asset_res['Cache-Control'])
                asset_res.close()

                with self.assertRaises(app_urls.Http404):
                    app_urls._spa(rf.get('/assets/missing.js'), 'assets/missing.js')

                with self.assertRaises(app_urls.Http404):
                    app_urls._spa(rf.get('/../etc/passwd'), '../etc/passwd')

    def test_security_logging_redacts_secrets(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get('/api/v1/session')
        csrf = client.cookies['csrftoken'].value
        secret_pwd = 'super-secret-wrong-password-12345'
        with self.assertLogs('udhari.security', level='INFO') as logs:
            res = client.post(
                '/api/v1/auth/login',
                {'username': 'nobody_here', 'password': secret_pwd},
                format='json',
                HTTP_X_CSRFTOKEN=csrf,
            )
        self.assertEqual(res.status_code, 400)
        joined = '\n'.join(logs.output)
        self.assertIn('event=login_failed', joined)
        self.assertNotIn(secret_pwd, joined)
