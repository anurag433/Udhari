import logging
from django.conf import settings
from django.http import HttpResponse

class PrivateAccessLog(logging.Filter):
    def filter(self, record):
        needle = settings.OPERATOR_BASE.rstrip('/')
        if needle in record.getMessage() or (record.exc_text and needle in record.exc_text):
            record.msg = 'Private operations request'
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True

class OperationsHeaders:
    def __init__(self,get_response):
        self.get_response=get_response
    def __call__(self,request):
        private=request.path.startswith(settings.OPERATOR_BASE) or request.path==settings.OPERATOR_BASE.rstrip('/')
        recovery=request.path.startswith(('/api/v1/auth/assisted/','/api/v1/me/recovery/'))
        if not private and not recovery:return self.get_response(request)
        from .views import policy
        host=request.get_host()
        if request.path==settings.OPERATOR_BASE.rstrip('/'):
            return policy(HttpResponse('Not found',status=404))
        origin=request.headers.get('Origin')
        allowed_origins={request.scheme+'://'+host}
        if recovery:
            allowed_origins.update(settings.ALLOWED_FRONTEND_ORIGINS)
        if origin and origin not in allowed_origins:
            from .security import audit
            audit(request,'origin_denied',False)
            return policy(HttpResponse('Request rejected',status=403))
        if request.method not in ('GET','HEAD'):
            size=request.META.get('CONTENT_LENGTH') or '0'
            if not size.isdigit() or int(size)>8192 or len(request.body)>8192:
                return policy(HttpResponse(status=413))
        return policy(self.get_response(request))
