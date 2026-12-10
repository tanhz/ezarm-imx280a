#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Windows-side agent status collector.

Reads the JSON files written by write_status.ps1 and exposes:
  GET /status      -> JSON summary (for dashboards)
  GET /status.txt  -> plain text "tool,state" lines (for the i.MX280A board,
                      whose Python 2 json module is broken)

Run on the Windows 11 PC:
  python agent_status_collector.py

Binds 0.0.0.0:8765 so the board can reach it over the LAN. Only status fields
are exposed -- no tokens, no paths beyond the project folder name.
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
STATUS_DIR = os.environ.get('AGENT_STATUS_DIR',
                            os.path.join(os.path.expanduser('~'), '.agent-status'))
TOOLS = ['claude', 'codebuddy', 'codex', 'antigravity']
STALE_AFTER = 120        # seconds without an update -> treat as idle


def read_status():
    result = {}
    now = int(time.time())
    for tool in TOOLS:
        path = os.path.join(STATUS_DIR, tool + '.json')
        entry = {'tool': tool, 'state': 'idle', 'project': '',
                 'updated_at': 0, 'stale': True}
        try:
            with open(path, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
            entry.update({
                'tool': tool,
                'state': data.get('state', 'idle'),
                'project': data.get('project', ''),
                'updated_at': data.get('updated_at', 0),
            })
            entry['stale'] = (now - entry['updated_at']) > STALE_AFTER
        except (IOError, ValueError, TypeError):
            pass
        if entry['stale']:
            entry['state'] = 'idle'
        result[tool] = entry
    return {'now': now, 'tools': result}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        path = self.path.split('?')[0]
        status = read_status()
        if path == '/status':
            body = json.dumps(status, ensure_ascii=False).encode('utf-8')
            ctype = 'application/json; charset=utf-8'
        elif path == '/status.txt':
            lines = ['%s,%s' % (t, status['tools'][t]['state']) for t in TOOLS]
            body = ('\n'.join(lines) + '\n').encode('utf-8')
            ctype = 'text/plain; charset=utf-8'
        else:
            body = b'Not Found'
            ctype = 'text/plain; charset=utf-8'
            self.send_response(404)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def main():
    print('status dir: %s' % STATUS_DIR)
    print('serving on http://0.0.0.0:%d' % PORT)
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == '__main__':
    main()
