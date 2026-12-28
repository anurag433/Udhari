import logging
import time
import uuid
from django.db import connection, transaction
from rest_framework.parsers import JSONParser
from rest_framework.exceptions import ParseError

class ObjectParser(JSONParser):

    def parse(self, stream, media_type=None, parser_context=None):
        value = super().parse(stream, media_type, parser_context)
        if not isinstance(value, dict):
            raise ParseError('Expected a JSON object.')
        return value

class RequestLog:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.monotonic()
        rid = uuid.uuid4().hex
        request.request_id = rid
        financial_read = request.method == 'GET' and request.path.startswith(('/api/v1/dashboard', '/api/v1/groups', '/api/v1/notifications'))
        if financial_read and (not connection.in_atomic_block):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                response = self.get_response(request)
        else:
            response = self.get_response(request)
        response['X-Request-ID'] = rid
        if request.path.startswith('/api/'):
            response['Cache-Control'] = 'private, no-store'
            user = getattr(request, 'user', None)
            route = getattr(getattr(request, 'resolver_match', None), 'route', 'unmatched')
            from django.conf import settings
            if request.path.startswith(settings.OPERATOR_BASE):
                route = 'private-operations'
            logging.getLogger('udhari.request').info('request=%s actor=%s action=%s route=%s status=%d duration_ms=%d', rid, getattr(user, 'pk', None), request.method, route, response.status_code, (time.monotonic() - start) * 1000)
        return response
