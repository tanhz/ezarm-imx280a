#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Pull Windows agent status from the collector and forward it to the web HMI.

The board's Python 2.7 json module is broken (missing 'hex' codec), so the
collector exposes a plain-text /status.txt endpoint and this script uses only
socket + string splitting.

Usage (on board):
    python /root/agent_status.py <windows_ip> <windows_port> <hmi_ip>

Defaults: windows 172.168.100.9:8765, HMI 172.168.100.9:9001
"""
import socket
import sys
import time

WINDOWS_IP = sys.argv[1] if len(sys.argv) > 1 else '172.168.100.9'
WINDOWS_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
HMI_IP = sys.argv[3] if len(sys.argv) > 3 else '172.168.100.9'
HMI_PORT = 9001
INTERVAL = 2.0

TOOLS = ['claude', 'codebuddy', 'codex', 'antigravity']


def fetch_status():
    """Return a dict tool->state from GET /status.txt."""
    s = socket.create_connection((WINDOWS_IP, WINDOWS_PORT), 3)
    try:
        request = 'GET /status.txt HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n' % WINDOWS_IP
        s.sendall(request)
        buf = ''
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
    finally:
        s.close()
    if '\r\n\r\n' in buf:
        buf = buf.split('\r\n\r\n', 1)[1]
    result = {}
    for line in buf.splitlines():
        parts = line.strip().split(',')
        if len(parts) == 2 and parts[0] in TOOLS:
            result[parts[0]] = parts[1]
    return result


def main():
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dest = (HMI_IP, HMI_PORT)
    print 'agent status -> %s:%d from %s:%d' % (HMI_IP, HMI_PORT, WINDOWS_IP, WINDOWS_PORT)
    while True:
        try:
            states = fetch_status()
            # wire format: claude:running,codebuddy:idle,codex:approval,antigravity:running
            payload = ','.join('%s:%s' % (t, states.get(t, 'idle')) for t in TOOLS)
            udp.sendto(payload, dest)
            print payload
        except Exception as e:
            print 'error: %s' % e
        time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
