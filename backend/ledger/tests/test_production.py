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
            'DATABASE_URL': 'postgresql://udhari_user:p%40ss%2F123@ep-cool-rain.us-east-2.aws.neon.tech:5432/neondb?sslmode=require&channel_binding=require&connect_timeout=15',
        }
        with patch.dict(os.environ, env, clear=False):
            cfg = app_settings._database_config(production=True)
        self.assertEqual(cfg['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(cfg['NAME'], 'neondb')
        self.assertEqual(cfg['USER'], 'udhari_user')
        self.assertEqual(cfg['PASSWORD'], 'p@ss/123')
        self.assertEqual(cfg['HOST'], 'ep-cool-rain.us-east-2.aws.neon.tech')
        self.assertEqual(cfg['PORT'], '5432')
        self.assertEqual(cfg['CONN_MAX_AGE'], 60)
        self.assertTrue(cfg['CONN_HEALTH_CHECKS'])
        self.assertEqual(cfg['OPTIONS']['sslmode'], 'require')
        self.assertEqual(cfg['OPTIONS']['channel_binding'], 'require')
        self.assertEqual(cfg['OPTIONS']['connect_timeout'], 15)
        self.assertNotIn('prepare_threshold', cfg['OPTIONS'])

    def test_neon_pooler_url_disables_prepared_statements_and_conn_max_age(self):
        env = {
            'DATABASE_URL': 'postgresql://neondb_owner:secret@ep-cool-rain-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require',
        }
        with patch.dict(os.environ, env, clear=False):
            cfg = app_settings._database_config(production=True)
        self.assertEqual(cfg['CONN_MAX_AGE'], 0)
        self.assertIsNone(cfg['OPTIONS']['prepare_threshold'])

    def test_database_url_rejects_non_postgres(self):
        with patch.dict(os.environ, {'DATABASE_URL': 'sqlite:///tmp/test.db'}, clear=False):
            with self.assertRaises(ValueError):
                app_settings._database_config(production=True)


class HealthAndErrorTests(TransactionTestCase):
    def test_health_and_live_endpoints(self):
        client = APIClient()
        for path in ('/livez', '/healthz', '/api/v1/health'):
            res = client.get(path)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json(), {'status': 'ok'})
            self.assertIn('no-store', res['Cache-Control'])
            head_res = client.head(path)
            self.assertEqual(head_res.status_code, 200)

        with patch('ledger.common.connection.cursor', side_effect=DatabaseError('db credentials secret')):
            live_res = client.get('/livez')
            self.assertEqual(live_res.status_code, 200)
            res = client.get('/healthz')
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json(), {'status': 'unavailable'})
        self.assertNotIn('secret', res.content.decode())
        self.assertIn('no-store', res['Cache-Control'])

    def test_origin_boundary_for_recovery_vs_operator_portal(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get('/api/v1/session')
        csrf = client.cookies['csrftoken'].value
        with override_settings(
            ALLOWED_FRONTEND_ORIGINS=('https://udhari.vercel.app',),
            CSRF_TRUSTED_ORIGINS=['https://udhari.vercel.app'],
        ):
            # Allowed frontend origin may reach user assisted-recovery endpoints
            rec_res = client.post(
                '/api/v1/auth/assisted/verify',
                {'username': 'missing', 'question': 0, 'answer': 'x', 'assistance_key': 'y'},
                format='json',
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_ORIGIN='https://udhari.vercel.app',
            )
            self.assertEqual(rec_res.status_code, 400)
            # Operator portal still strictly rejects any external Origin
            ops_res = client.post(
                settings.OPERATOR_BASE + 'service/login',
                {'username': 'operator', 'password': 'invalid'},
                format='json',
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_ORIGIN='https://udhari.vercel.app',
            )
            self.assertEqual(ops_res.status_code, 403)

    def test_cors_headers_on_preflight_session_and_errors(self):
        origin = 'https://udhari-do.vercel.app'
        with override_settings(
            CORS_ALLOWED_ORIGINS=[origin],
            CORS_ALLOW_CREDENTIALS=True,
            CSRF_TRUSTED_ORIGINS=[origin],
            ALLOWED_FRONTEND_ORIGINS=(origin,),
        ):
            client = APIClient(enforce_csrf_checks=True)
            pre = client.options(
                '/api/v1/session',
                HTTP_ORIGIN=origin,
                HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
                HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,x-csrftoken',
            )
            self.assertEqual(pre.status_code, 200)
            self.assertEqual(pre['Access-Control-Allow-Origin'], origin)
            self.assertEqual(pre['Access-Control-Allow-Credentials'], 'true')

            sess = client.get('/api/v1/session', HTTP_ORIGIN=origin)
            self.assertEqual(sess.status_code, 200)
            self.assertEqual(sess['Access-Control-Allow-Origin'], origin)
            self.assertEqual(sess['Access-Control-Allow-Credentials'], 'true')
            self.assertIn('csrf_token', sess.json())

            # Error responses (401, 404, 403 CSRF) must also include CORS headers
            unauth = client.get('/api/v1/groups', HTTP_ORIGIN=origin)
            self.assertEqual(unauth.status_code, 401)
            self.assertEqual(unauth['Access-Control-Allow-Origin'], origin)
            self.assertEqual(unauth['Access-Control-Allow-Credentials'], 'true')

            missing = client.get('/api/v1/nonexistent-endpoint', HTTP_ORIGIN=origin)
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing['Access-Control-Allow-Origin'], origin)

            csrf_err = client.post('/api/v1/auth/login', {'username': 'u', 'password': 'p'}, format='json', HTTP_ORIGIN=origin)
            self.assertEqual(csrf_err.status_code, 403)
            self.assertEqual(csrf_err['Access-Control-Allow-Origin'], origin)

            # Disallowed origin and private operator path must not receive CORS allow headers
            evil = client.get('/api/v1/session', HTTP_ORIGIN='https://evil.example')
            self.assertNotIn('Access-Control-Allow-Origin', evil)

            ops = client.get(settings.OPERATOR_BASE, HTTP_ORIGIN=origin)
            self.assertNotIn('Access-Control-Allow-Origin', ops)

    def test_cross_origin_registration_and_authenticated_session_flow(self):
        origin = 'https://udhari-do.vercel.app'
        with override_settings(
            CORS_ALLOWED_ORIGINS=[origin],
            CORS_ALLOW_CREDENTIALS=True,
            CSRF_TRUSTED_ORIGINS=[origin],
            ALLOWED_FRONTEND_ORIGINS=(origin,),
        ):
            client = APIClient(enforce_csrf_checks=True)
            sess = client.get('/api/v1/session', HTTP_ORIGIN=origin)
            self.assertEqual(sess.status_code, 200)
            csrf = sess.json()['csrf_token']

            reg = client.post(
                '/api/v1/auth/register',
                {
                    'full_name': 'Asha Shah',
                    'username': 'asha_cross_origin',
                    'password': 'a strong cross origin passphrase',
                    'answers': [
                        {'question': 0, 'answer': 'first school'},
                        {'question': 1, 'answer': 'nickname'},
                        {'question': 2, 'answer': 'pune'},
                    ],
                },
                format='json',
                HTTP_ORIGIN=origin,
                HTTP_X_CSRFTOKEN=csrf,
            )
            self.assertEqual(reg.status_code, 201, reg.content)
            self.assertEqual(reg['Access-Control-Allow-Origin'], origin)
            self.assertEqual(reg['Access-Control-Allow-Credentials'], 'true')
            body = reg.json()
            self.assertIn('recovery_code', body)
            self.assertIn('csrf_token', body)

            # Subsequent authenticated read and write use the rotated CSRF token and session cookie
            me = client.get('/api/v1/me', HTTP_ORIGIN=origin)
            self.assertEqual(me.status_code, 200)
            self.assertEqual(me['Access-Control-Allow-Origin'], origin)
            self.assertEqual(me.json()['username'], 'asha_cross_origin')

            grp = client.post(
                '/api/v1/groups',
                {'name': 'Flat 101', 'description': ''},
                format='json',
                HTTP_ORIGIN=origin,
                HTTP_X_CSRFTOKEN=body['csrf_token'],
            )
            self.assertEqual(grp.status_code, 201, grp.content)
            self.assertEqual(grp['Access-Control-Allow-Origin'], origin)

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
