#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SSD1306 0.96" 128x64 SPI OLED driver for EasyARM i.MX280A.

Wiring (SPI2 / SSP2):
    VCC -> J1-24 (3.3V)   GND -> J1-23
    D0/SCK -> J1-15        D1/MOSI -> J1-16
    CS -> J1-14 (SSP2 SS0, driven by spidev)
    DC -> J2-9  (GPIO3_8,  sysfs gpio104)
    RES -> J2-10 (GPIO3_9, sysfs gpio105)

Python 2.7 only. No spidev module: uses fcntl.ioctl + struct directly.
Run `python /root/ssd1306.py` for a self-test.
"""
import array
import fcntl
import math
import os
import struct
import sys
import time

WIDTH = 128
HEIGHT = 64
DC = 104                 # GPIO3_8  / J2-9
RES = 105                # GPIO3_9  / J2-10
SPI_DEV = '/dev/spidev1.0'
SPI_SPEED = 8000000

_SPI_MAGIC = ord('k')


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (_SPI_MAGIC << 8) | nr


_SPI_WR_MODE = _ioc(1, 1, 1)
_SPI_WR_BITS = _ioc(1, 3, 1)
_SPI_WR_SPEED = _ioc(1, 4, 4)
_SPI_MESSAGE = _ioc(1, 0, 32)        # sizeof(struct spi_ioc_transfer)


# 5x7 font, column-major, bit0 = top row.
_FONT = {
    ' ': [0x00, 0x00, 0x00, 0x00, 0x00],
    '0': [0x3E, 0x51, 0x49, 0x45, 0x3E],
    '1': [0x00, 0x42, 0x7F, 0x40, 0x00],
    '2': [0x42, 0x61, 0x51, 0x49, 0x46],
    '3': [0x21, 0x41, 0x45, 0x4B, 0x31],
    '4': [0x18, 0x14, 0x12, 0x7F, 0x10],
    '5': [0x27, 0x45, 0x45, 0x45, 0x39],
    '6': [0x3C, 0x4A, 0x49, 0x49, 0x30],
    '7': [0x01, 0x71, 0x09, 0x05, 0x03],
    '8': [0x36, 0x49, 0x49, 0x49, 0x36],
    '9': [0x06, 0x49, 0x49, 0x29, 0x1E],
    'A': [0x7E, 0x11, 0x11, 0x11, 0x7E],
    'B': [0x7F, 0x49, 0x49, 0x49, 0x36],
    'C': [0x3E, 0x41, 0x41, 0x41, 0x22],
    'D': [0x7F, 0x41, 0x41, 0x22, 0x1C],
    'E': [0x7F, 0x49, 0x49, 0x49, 0x41],
    'F': [0x7F, 0x09, 0x09, 0x09, 0x01],
    'G': [0x3E, 0x41, 0x49, 0x49, 0x7A],
    'H': [0x7F, 0x08, 0x08, 0x08, 0x7F],
    'I': [0x00, 0x41, 0x7F, 0x41, 0x00],
    'J': [0x20, 0x40, 0x41, 0x3F, 0x01],
    'K': [0x7F, 0x08, 0x14, 0x22, 0x41],
    'L': [0x7F, 0x40, 0x40, 0x40, 0x40],
    'M': [0x7F, 0x02, 0x0C, 0x02, 0x7F],
    'N': [0x7F, 0x04, 0x08, 0x10, 0x7F],
    'O': [0x3E, 0x41, 0x41, 0x41, 0x3E],
    'P': [0x7F, 0x09, 0x09, 0x09, 0x06],
    'Q': [0x3E, 0x41, 0x51, 0x21, 0x5E],
    'R': [0x7F, 0x09, 0x19, 0x29, 0x46],
    'S': [0x46, 0x49, 0x49, 0x49, 0x31],
    'T': [0x01, 0x01, 0x7F, 0x01, 0x01],
    'U': [0x3F, 0x40, 0x40, 0x40, 0x3F],
    'V': [0x1F, 0x20, 0x40, 0x20, 0x1F],
    'W': [0x3F, 0x40, 0x38, 0x40, 0x3F],
    'X': [0x63, 0x14, 0x08, 0x14, 0x63],
    'Y': [0x07, 0x08, 0x70, 0x08, 0x07],
    'Z': [0x61, 0x51, 0x49, 0x45, 0x43],
    '-': [0x08, 0x08, 0x08, 0x08, 0x08],
    '.': [0x00, 0x60, 0x60, 0x00, 0x00],
    ':': [0x00, 0x36, 0x36, 0x00, 0x00],
    '/': [0x20, 0x10, 0x08, 0x04, 0x02],
    '=': [0x14, 0x14, 0x14, 0x14, 0x14],
}


def _gpio_export(n):
    if not os.path.exists('/sys/class/gpio/gpio%d' % n):
        f = open('/sys/class/gpio/export', 'w')
        f.write(str(n))
        f.close()


def _gpio_direction(n, d):
    f = open('/sys/class/gpio/gpio%d/direction' % n, 'w')
    f.write(d)
    f.close()


def _gpio_set(n, v):
    f = open('/sys/class/gpio/gpio%d/value' % n, 'w')
    f.write('1' if v else '0')
    f.close()


class SSD1306(object):
    def __init__(self, dev=SPI_DEV, dc=DC, res=RES):
        self.dc = dc
        self.res = res
        _gpio_export(dc)
        _gpio_export(res)
        _gpio_direction(dc, 'out')
        _gpio_direction(res, 'out')
        self.fd = os.open(dev, os.O_RDWR)
        fcntl.ioctl(self.fd, _SPI_WR_MODE, struct.pack('B', 0))
        fcntl.ioctl(self.fd, _SPI_WR_BITS, struct.pack('B', 8))
        fcntl.ioctl(self.fd, _SPI_WR_SPEED, struct.pack('I', SPI_SPEED))
        self.fb = bytearray(WIDTH * HEIGHT / 8)
        self.init()

    def _xfer(self, data):
        a = array.array('B', data)
        addr, n = a.buffer_info()
        tr = struct.pack('<QQIIHBBI', addr, 0, n, 0, 0, 8, 0, 0)
        fcntl.ioctl(self.fd, _SPI_MESSAGE, tr)

    def _cmd(self, vals):
        _gpio_set(self.dc, 0)
        self._xfer(vals)

    def _data(self, vals):
        _gpio_set(self.dc, 1)
        self._xfer(vals)

    def init(self):
        _gpio_set(self.res, 0)
        time.sleep(0.05)
        _gpio_set(self.res, 1)
        time.sleep(0.15)
        self._cmd([
            0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
            0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
            0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6,
        ])

    def clear(self):
        self.fb[:] = '\x00' * len(self.fb)

    def pixel(self, x, y, on=True):
        if x < 0 or x >= WIDTH or y < 0 or y >= HEIGHT:
            return
        i = (y >> 3) * WIDTH + x
        bit = 1 << (y & 7)
        if on:
            self.fb[i] |= bit
        else:
            self.fb[i] &= ~bit

    def text(self, x, y, s):
        fb = self.fb
        for ch in s.upper():
            glyph = _FONT.get(ch, _FONT[' '])
            for col in range(5):
                bits = glyph[col]
                px = x + col
                for row in range(7):
                    if bits & (1 << row):
                        py = y + row
                        fb[(py >> 3) * WIDTH + px] |= 1 << (py & 7)
            x += 6

    def rect(self, x0, y0, x1, y1, on=True):
        for x in range(x0, x1 + 1):
            self.pixel(x, y0, on)
            self.pixel(x, y1, on)
        for y in range(y0, y1 + 1):
            self.pixel(x0, y, on)
            self.pixel(x1, y, on)

    def _prepare_horizon(self, cx, cy, r):
        ring = []
        i = 0
        while i < 360:
            t = i * math.pi / 180.0
            ring.append((int(cx + r * math.cos(t)), int(cy + r * math.sin(t))))
            i += 3
        wings = [(x, cy) for x in range(cx - 10, cx + 11) if abs(x - cx) > 2]
        wings.append((cx, cy - 2))
        wings.append((cx, cy + 2))
        self._hring = ring
        self._hwings = wings

    def horizon(self, cx, cy, r, roll_deg, pitch_deg, pitch_scale=0.8):
        """Draw a light-weight artificial horizon: circle + tilted line + wings.

        Only ~200 pixels are touched per frame, so the sampling loop stays fast.
        The line is clipped to the circle; small downward ticks mark the ground
        side of the horizon.
        """
        if not hasattr(self, '_hring') or (self._hcx, self._hcy, self._hr) != (cx, cy, r):
            self._hcx, self._hcy, self._hr = cx, cy, r
            self._prepare_horizon(cx, cy, r)
        a = -roll_deg * math.pi / 180.0
        ca, sa = math.cos(a), math.sin(a)
        pitch_px = pitch_deg * pitch_scale
        fb = self.fb
        r2 = r * r

        for x, y in self._hring:
            fb[(y >> 3) * WIDTH + x] |= 1 << (y & 7)
        # horizon line: solve ry = pitch_px for each column inside the circle
        x = -r
        while x <= r:
            dx = x
            if abs(ca) > 0.01:
                dy = (pitch_px - dx * sa) / ca
                if dx * dx + dy * dy <= r2:
                    yy = cy + int(round(dy))
                    fb[(yy >> 3) * WIDTH + cx + dx] |= 1 << (yy & 7)
                    if (x + r) % 8 == 0:           # small tick on the ground side
                        fb[((yy + 1) >> 3) * WIDTH + cx + dx] |= 1 << ((yy + 1) & 7)
                        fb[((yy + 2) >> 3) * WIDTH + cx + dx] |= 1 << ((yy + 2) & 7)
            x += 1
        for x, y in self._hwings:
            fb[(y >> 3) * WIDTH + x] |= 1 << (y & 7)

    def show(self):
        self._cmd([0x21, 0, WIDTH - 1, 0x22, 0, HEIGHT / 8 - 1])
        self._data(self.fb)
        self._cmd([0xAF])

    def close(self):
        os.close(self.fd)


def self_test():
    oled = SSD1306()
    oled.clear()
    oled.text(2, 1, 'ROLL 12.3')
    oled.text(2, 9, 'PITCH -4.5')
    oled.text(2, 24, 'YAW 87.6')
    oled.horizon(96, 42, 20, 15, -5)
    oled.show()
    print 'OLED self-test displayed'
    oled.close()


if __name__ == '__main__':
    self_test()
