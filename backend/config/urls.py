import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.urls import include, path, re_path

from ledger import accounts, common, schema, views
from operations import serializers as ops_forms
from operations import views as operations

_STATIC_ASSET_EXTS = {
    '.js', '.css', '.svg', '.png', '.jpg', '.jpeg', '.webp',
    '.ico', '.map', '.json', '.txt', '.woff', '.woff2', '.ttf',
}
_PUBLIC_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def _hidden_admin(request, *_args, **_kwargs):
    return HttpResponse('Not found', status=404, content_type='text/plain')


def _api_not_found(request, *_args, **_kwargs):
    if request.path.startswith(settings.OPERATOR_BASE):
        return HttpResponse('Not found', status=404, content_type='text/plain')
    return JsonResponse({'code': 'not_found', 'message': 'Not found.', 'field_errors': {}}, status=404)


def _spa(request, path=''):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponse('Not found', status=404, content_type='text/plain')
    root = settings.SPA_DIST.resolve()
    index = root / 'index.html'
    if not index.is_file():
        raise Http404()
    clean = path.lstrip('/')
    asset = (root / clean).resolve() if clean else index
    if not asset.is_relative_to(root):
        raise Http404()
    if clean and asset.is_file():
        mime = mimetypes.guess_type(str(asset))[0] or 'application/octet-stream'
        response = FileResponse(asset.open('rb'), content_type=mime)
        if clean.startswith('assets/'):
            response['Cache-Control'] = 'public, max-age=31536000, immutable'
        else:
            response['Cache-Control'] = 'public, max-age=3600'
        return response
    if clean and (clean.startswith('assets/') or Path(clean).suffix.lower() in _STATIC_ASSET_EXTS):
        raise Http404()
    response = FileResponse(index.open('rb'), content_type='text/html; charset=utf-8')
    response['Cache-Control'] = 'no-cache'
    response['Content-Security-Policy'] = _PUBLIC_CSP
    return response


prefix = 'api/v1/'
urlpatterns = [
    path('livez', common.live),
    path('healthz', common.health),
    path(prefix + 'health', common.health),
    path(prefix + 'session', accounts.session),
    path(prefix + 'me', accounts.me),
    path(prefix + 'auth/logout', accounts.signout),
    path(prefix + 'auth/password', accounts.change_password),
    path(prefix + 'dashboard', views.home),
    path(prefix + 'groups', views.circles),
    path(prefix + 'groups/join', views.enter),
    path(prefix + 'notifications', views.inbox),
    path(prefix + 'notifications/read-all', views.inbox, {'all_read': True}),
    path(prefix + 'notifications/<uuid:n>', views.inbox),
]

for action in ('login', 'register', 'recover/start', 'recover/verify', 'recover/reset'):
    urlpatterns.append(path(prefix + 'auth/' + action, accounts.auth, {'action': action}))

routes = [
    ('', 'group', ['GET', 'PATCH']),
    ('/members', 'members', ['GET']),
    ('/members/<uuid:entity>', 'member', ['PATCH', 'DELETE']),
    ('/expenses', 'expenses', ['GET', 'POST']),
    ('/expenses/preview', 'preview', ['POST']),
    ('/expenses/<uuid:entity>', 'expense', ['GET', 'PATCH', 'DELETE']),
    ('/repayments', 'repayments', ['GET', 'POST']),
]
for route in ('confirm', 'reject', 'cancel'):
    routes.append(('/repayments/<uuid:entity>/' + route, route, ['POST']))
for route in ('leave', 'archive', 'rotate-code', 'transfer-owner', 'reminders'):
    routes.append(('/' + route, route, ['POST']))
for route in ('balances', 'history', 'export'):
    routes.append(('/' + route, route, ['GET']))
for suffix, route, methods in routes:
    urlpatterns.append(path(prefix + 'groups/<uuid:g>' + suffix, views.group_endpoint(route, methods)))

urlpatterns += [path('api/openapi.json', schema.document), path('api/docs/', schema.docs)]
urlpatterns += [
    path(settings.OPERATOR_BASE.strip('/') + '/', include('operations.urls')),
    path(prefix + 'auth/assisted/verify', operations.assisted('challenge', ops_forms.Challenge)),
    path(prefix + 'auth/assisted/reset', operations.assisted('reset', ops_forms.Reset)),
    path(prefix + 'me/recovery/assistance', operations.configure_factor, {'kind': 'assistance'}),
    path(prefix + 'me/recovery/personal', operations.configure_factor, {'kind': 'personal'}),
    path(prefix + 'me/security-alerts', operations.alerts),
    path('admin', _hidden_admin),
    re_path(r'^admin/.*$', _hidden_admin),
    re_path(r'^api/.*$', _api_not_found),
]

if settings.SERVE_SPA:
    urlpatterns.append(re_path(r'^(?P<path>.*)$', _spa))

handler404 = common.not_found
handler500 = common.server_error
