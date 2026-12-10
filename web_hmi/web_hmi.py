#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Web HMI for the EasyARM i.MX280A / MPU6050 attitude streamer.

Receives UDP data from the board and serves a live visualization page.

    python3 web_hmi.py            # UDP :9000 attitude, :9001 agent status, HTTP :18080

Open http://localhost:18080 in a browser.
No third-party dependencies (Python 3 stdlib only).
"""
import json
import os
import socket
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

UDP_IP = '0.0.0.0'
UDP_PORT = 9000
AGENT_UDP_PORT = 9001
HTTP_PORT = 18080
HISTORY_LEN = 300
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_latest = {
    'seq': 0, 't': 0,
    'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0,
    'ax': 0.0, 'ay': 0.0, 'az': 0.0,
    'gx': 0.0, 'gy': 0.0, 'gz': 0.0,
    'temp': 0.0,
}
_history = deque(maxlen=HISTORY_LEN)
_last_rx = [0.0]
_agents = {'claude': 'idle', 'codebuddy': 'idle', 'codex': 'idle', 'antigravity': 'idle'}
_agent_rx = [0.0]
_lock = threading.Lock()


def udp_receiver():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((UDP_IP, UDP_PORT))
    print('UDP listening on %s:%d' % (UDP_IP, UDP_PORT))
    while True:
        try:
            data, _ = sock.recvfrom(2048)
        except OSError:
            break
        try:
            parts = data.decode('utf-8').strip().split(',')
            if len(parts) != 12:
                continue
            keys = ['seq', 't', 'roll', 'pitch', 'yaw', 'ax', 'ay', 'az',
                    'gx', 'gy', 'gz', 'temp']
            obj = {}
            for k, v in zip(keys, parts):
                obj[k] = float(v)
        except (ValueError, UnicodeDecodeError):
            continue
        with _lock:
            _latest.clear()
            _latest.update(obj)
            _history.append({
                't': obj.get('t', 0),
                'roll': obj.get('roll', 0.0),
                'pitch': obj.get('pitch', 0.0),
                'yaw': obj.get('yaw', 0.0),
            })
            _last_rx[0] = time.time()


def agent_receiver():
    """Receive 'claude:running,codebuddy:idle,...' from the board."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((UDP_IP, AGENT_UDP_PORT))
    print('UDP listening on %s:%d (agent status)' % (UDP_IP, AGENT_UDP_PORT))
    while True:
        try:
            data, _ = sock.recvfrom(2048)
        except OSError:
            break
        try:
            text = data.decode('utf-8').strip()
            states = {}
            for item in text.split(','):
                parts = item.split(':')
                if len(parts) == 2 and parts[0] in _agents:
                    states[parts[0]] = parts[1]
            if states:
                with _lock:
                    _agents.update(states)
                    _agent_rx[0] = time.time()
        except (ValueError, UnicodeDecodeError):
            continue


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/data':
            with _lock:
                payload = {
                    'latest': dict(_latest),
                    'history': list(_history),
                    'last_rx': _last_rx[0],
                    'agents': dict(_agents),
                    'agent_rx': _agent_rx[0],
                    'now': time.time(),
                }
            body = json.dumps(payload).encode('utf-8')
            self._send(200, 'application/json; charset=utf-8', body)
        elif path in ('/', '/index.html'):
            try:
                with open(os.path.join(BASE_DIR, 'index.html'), 'rb') as f:
                    body = f.read()
            except IOError:
                body = b'index.html not found'
                self._send(404, 'text/plain; charset=utf-8', body)
                return
            self._send(200, 'text/html; charset=utf-8', body)
        else:
            self._send(404, 'text/plain; charset=utf-8', b'Not Found')

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass          # keep the console quiet


def main():
    t = threading.Thread(target=udp_receiver, daemon=True)
    t.start()
    ta = threading.Thread(target=agent_receiver, daemon=True)
    ta.start()
    server = ThreadingHTTPServer(('0.0.0.0', HTTP_PORT), Handler)
    print('HTTP serving on http://localhost:%d' % HTTP_PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nstopping')
        server.shutdown()


if __name__ == '__main__':
    main()
