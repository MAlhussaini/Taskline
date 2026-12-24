"""Adapt the existing HTTP handlers without duplicating Taskline business rules."""
import io
import json
from email.message import Message


def dispatch(app, method, path, body=b'', headers=None, trusted=False):
    class MemoryHandler(app.TodoHandler):
        def __init__(self):
            self.command, self.path = method, path
            self.headers = Message()
            for key, value in (headers or {}).items():
                self.headers[key] = value
            self.headers['Content-Length'] = str(len(body))
            self.rfile, self.wfile = io.BytesIO(body), io.BytesIO()
            self.client_address = ('127.0.0.1', 0)
            self.request_version = 'HTTP/1.1'
            self.requestline = method + ' ' + path.split('?')[0]
            self._session_token = None
            self.status, self.response_headers = 200, []
        def send_response(self, code, message=None):
            self.status = code
        def send_header(self, key, value):
            self.response_headers.append((key, str(value)))
        def end_headers(self):
            from accounts import security_headers
            security_headers(self)
        def log_message(self, *args):
            pass
    handler = MemoryHandler()
    fn = getattr(app.TodoHandler, 'do_' + method, None)
    if fn is None:
        return 405, [], b'{}'
    if trusted:
        fn.__wrapped__(handler)
    else:
        fn(handler)
    return handler.status, handler.response_headers, handler.wfile.getvalue()


def business(app, method, path, payload=None):
    status, _, body = dispatch(app, method, path, json.dumps(payload or {}).encode(),
                              {'Content-Type':'application/json'}, trusted=True)
    try:
        result = json.loads(body)
    except ValueError:
        result = {'error':'Resource not found'}
    if status >= 400:
        from ai_tools import IntegrationError
        raise IntegrationError(status, 'business_error', result.get('error', 'Request rejected'))
    return result
