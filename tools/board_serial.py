#!/usr/bin/env python3
"""Run a command on the EasyARM i.MX28 board over /dev/ttyUSB0 (115200 8N1)."""
import os, select, sys, termios, time

PORT = '/dev/ttyUSB0'

def rd(fd, secs):
    buf = b''
    end = time.time() + secs
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            d = os.read(fd, 4096)
            if d:
                buf += d
    return buf

def login(fd):
    buf = b''
    stage = 0
    end = time.time() + 8
    nudged = False
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            d = os.read(fd, 4096)
            buf += d
            low = buf.lower()
            if b'#' in d and stage == 0:
                return True                  # already logged in
            if b'login:' in low and stage == 0:
                os.write(fd, b'root\r'); stage = 1; buf = b''
            elif b'password:' in low and stage == 1:
                os.write(fd, b'root\r'); stage = 2; buf = b''
            elif b'#' in d and stage >= 2:
                return True
        elif not nudged:
            os.write(fd, b'\r'); nudged = True
    return stage >= 2

def run(cmd, wait=3):
    fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY)
    a = termios.tcgetattr(fd)
    a[0] = 0; a[1] = 0
    a[3] = termios.CREAD | termios.CLOCAL
    a[4] = termios.B115200; a[5] = termios.B115200
    a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 1
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIFLUSH)
    if not login(fd):
        os.close(fd)
        return 'LOGIN FAILED\n'
    os.write(fd, cmd.encode() + b'\r')
    out = rd(fd, wait)
    os.close(fd)
    return out.decode('utf-8', 'replace')

if __name__ == '__main__':
    print(run(' '.join(sys.argv[1:]), wait=float(os.environ.get('WAIT', '3'))))
