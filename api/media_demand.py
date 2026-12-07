"""Retired: publisher images are extracted during ordinary collection."""
from http.server import BaseHTTPRequestHandler
import json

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
        # Old queued deliveries cannot import a worker, claim work or fetch pages.
        return self.reply(410, {'error': 'image_discovery_retired'})

    def do_GET(self):
        return self.reply(405, {'error': 'method_not_allowed'})

    def log_message(self, *args):
        pass
