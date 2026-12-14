#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
MPU6050 (GY-521) attitude streamer for EasyARM i.MX280A.

Reads the sensor via I2C1 at 0x68, waits for the latched DATA_RDY interrupt on
GPIO3_26 (sysfs gpio122), applies gyro-bias calibration and a complementary
filter, then sends attitude + raw data to the PC over UDP as JSON.

Usage (on board):
    python /tmp/mpu_stream.py [pc_ip] [pc_port]
Default destination: 172.168.100.9:9000
"""
import fcntl
import math
import os
import socket
import struct
import sys
import time

try:
    import ssd1306
    OLED_AVAILABLE = True
except ImportError:
    OLED_AVAILABLE = False

I2C_BUS = '/dev/i2c-1'
ADDR = 0x68
I2C_SLAVE = 0x0703
GPIO_PATH = '/sys/class/gpio/gpio122'

G = 16384.0          # accel LSB/g, +/-2g
GYRO_LSB = 65.5      # gyro LSB/(deg/s), +/-500dps
D2R = math.pi / 180.0
R2D = 180.0 / math.pi
ALPHA = 0.98

PC_IP = sys.argv[1] if len(sys.argv) > 1 else '172.168.100.9'
PC_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 9000
SEND_EVERY = 2       # send one UDP packet every 2 samples (~62 Hz at 125 Hz sampling)


def gpio_write(path, value):
    f = open(path, 'w')
    f.write(value)
    f.close()


def reg_w(fd, reg, val):
    os.write(fd, chr(reg) + chr(val))


def reg_r(fd, reg, n=1):
    os.write(fd, chr(reg))
    return os.read(fd, n)


def int_pending(vfd, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        os.lseek(vfd, 0, os.SEEK_SET)
        if os.read(vfd, 1).strip() == '1':
            return True
        time.sleep(0.001)
    return False


def sample(fd):
    raw = reg_r(fd, 0x3B, 14)   # reading data clears DATA_RDY_INT (0x37=0x30)
    if len(raw) != 14:
        raise IOError('short I2C read: %d' % len(raw))
    return struct.unpack('>7h', raw)


def main():
    if not os.path.exists(GPIO_PATH):
        gpio_write('/sys/class/gpio/export', '122')
    gpio_write(GPIO_PATH + '/direction', 'in')
    gpio_write(GPIO_PATH + '/edge', 'none')

    fd = os.open(I2C_BUS, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, ADDR)

    reg_w(fd, 0x6B, 0x80)      # reset
    time.sleep(0.15)
    reg_w(fd, 0x6B, 0x01)      # wake, gyro-Y clock reference
    reg_w(fd, 0x1A, 0x00)      # DLPF 260 Hz
    reg_w(fd, 0x19, 0x3F)      # 8 kHz / 64 = 125 Hz
    reg_w(fd, 0x1B, 0x08)      # gyro +/-500 dps
    reg_w(fd, 0x1C, 0x00)      # accel +/-2 g
    reg_w(fd, 0x37, 0x30)      # INT latch + clear-on-any-read, push-pull, active high
    reg_w(fd, 0x38, 0x01)      # DATA_RDY_EN

    vfd = os.open(GPIO_PATH + '/value', os.O_RDONLY)
    os.lseek(vfd, 0, os.SEEK_SET)
    if os.read(vfd, 1).strip() == '1':
        sample(fd)

    # gyro bias calibration -- keep the module still
    n = 150
    bx = by = bz = 0.0
    for i in range(n):
        if not int_pending(vfd):
            break
        _, _, _, gx, gy, gz, _ = sample(fd)
        bx += gx
        by += gy
        bz += gz
    bx /= n
    by /= n
    bz /= n
    print 'bias: %.1f %.1f %.1f  streaming to %s:%d' % (bx, by, bz, PC_IP, PC_PORT)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dest = (PC_IP, PC_PORT)

    oled = None
    if OLED_AVAILABLE:
        try:
            oled = ssd1306.SSD1306()
            print 'oled: initialized'
        except Exception as e:
            print 'oled: init failed: %s' % e

    roll = pitch = yaw = 0.0
    if int_pending(vfd):
        ax, ay, az, _, _, _, _ = sample(fd)
        axn, ayn, azn = ax / G, ay / G, az / G
        roll = math.atan2(ayn, azn)
        pitch = math.atan2(-axn, math.sqrt(ayn * ayn + azn * azn))

    last = time.time()
    seq = 0
    sent = 0
    oled_tick = 0
    while True:
        if not int_pending(vfd):
            print 'INT timeout'
            break
        now = time.time()
        dt = now - last
        last = now
        if dt <= 0 or dt > 0.25:
            dt = 1.0 / 125.0
        ax, ay, az, gx, gy, gz, tmp = sample(fd)

        axn, ayn, azn = ax / G, ay / G, az / G
        acc_roll = math.atan2(ayn, azn)
        acc_pitch = math.atan2(-axn, math.sqrt(ayn * ayn + azn * azn))

        wx = (gx - bx) / GYRO_LSB * D2R
        wy = (gy - by) / GYRO_LSB * D2R
        wz = (gz - bz) / GYRO_LSB * D2R

        roll += wx * dt
        pitch += wy * dt
        yaw += wz * dt
        roll = ALPHA * roll + (1 - ALPHA) * acc_roll
        pitch = ALPHA * pitch + (1 - ALPHA) * acc_pitch

        if oled:
            oled_tick += 1
            if oled_tick >= 12:                 # ~8 Hz on this board (measured)
                oled_tick = 0
                oled.clear()
                oled.text(2, 1, 'ROLL %.1f' % (roll * R2D))
                oled.text(2, 9, 'PITCH %.1f' % (pitch * R2D))
                oled.text(2, 24, 'YAW %.1f' % (yaw * R2D))
                oled.horizon(96, 42, 20, roll * R2D, pitch * R2D)
                oled.show()

        seq += 1
        if seq % SEND_EVERY == 0:
            # plain CSV avoids the board's broken Python-2 json module
            fields = [seq, int(now * 1000),
                      round(roll * R2D, 2), round(pitch * R2D, 2), round(yaw * R2D, 2),
                      round(axn, 3), round(ayn, 3), round(azn, 3),
                      round(gx - bx, 1), round(gy - by, 1), round(gz - bz, 1),
                      round(tmp / 340.0 + 36.53, 1)]
            payload = ','.join(str(x) for x in fields)
            sock.sendto(payload, dest)
            sent += 1
            if sent % 200 == 0:
                print 'sent %d packets' % sent

    sock.close()
    os.close(vfd)
    os.close(fd)


if __name__ == '__main__':
    main()
