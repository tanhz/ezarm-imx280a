#!/usr/bin/env python3
"""Run a command on the EasyARM board over SSH (root/root)."""
import os, pty, select, sys, time

HOST = '172.168.100.150'
if len(sys.argv) > 1 and sys.argv[1].startswith('@'):
    with open(sys.argv[1][1:]) as f:
        cmd = f.read()
else:
    cmd = ' '.join(sys.argv[1:]) or 'echo connected; uname -a'

pid, fd = pty.fork()
if pid == 0:
    os.execvp('ssh', ['ssh', '-o', 'StrictHostKeyChecking=no',
                      '-o', 'UserKnownHostsFile=/dev/null',
                      '-o', 'ConnectTimeout=5',
                      'root@' + HOST, cmd])

out = b''
sent = False
end = time.time() + 30
while time.time() < end:
    r, _, _ = select.select([fd], [], [], 0.5)
    if r:
        try:
            d = os.read(fd, 4096)
        except OSError:
            break
        if not d:
            break
        out += d
        if not sent and b'password:' in out.lower():
            os.write(fd, b'root\n')
            sent = True
    wpid, _ = os.waitpid(pid, os.WNOHANG)
    if wpid:
        break

text = out.decode('utf-8', 'replace')
# strip the echoed password prompt line for cleaner output
print(text)
