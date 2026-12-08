"""A database-issued, single-use ticket authorizes one candidate check."""
from http.server import BaseHTTPRequestHandler
import json
import re

from roomquest.feed_registration import register
from roomquest.preview_worker import PreviewError


class handler(BaseHTTPRequestHandler):
    def reply(self, code, value):
        raw = json.dumps(value, separators=(',', ':')).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != '/api/feed-registration':
            return self.reply(404, {'error': 'not_found'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 96:
                return self.reply(400, {'error': 'invalid_dispatch'})
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.reply(400, {'error': 'invalid_dispatch'})
            body = json.loads(raw)
            if (not isinstance(body, dict) or set(body) != {'ticket'}
                    or not isinstance(body['ticket'], str)
                    or not re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', body['ticket'])):
                return self.reply(400, {'error': 'invalid_dispatch'})
        except (ValueError, TypeError):
            return self.reply(400, {'error': 'invalid_dispatch'})
        terminal = {}
        try:
            result = register(body['ticket'], terminal=terminal)
            status = 200
        except PreviewError:
            status, result = 503, {'error': 'collector_unavailable'}
        except Exception:
            status, result = 503, {'error': 'collector_failed'}
        return self.reply(status, {**result, **terminal})

    def do_GET(self):
        return self.reply(405, {'error': 'method_not_allowed'})

    def log_message(self, *args):
        # Dispatch credentials and publisher URLs do not belong in access logs.
        return

