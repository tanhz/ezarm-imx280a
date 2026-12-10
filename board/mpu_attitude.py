#!/usr/bin/env python
# MPU6050 on EasyARM i.MX280A: gyro calibration + complementary-filter attitude
# INT: GPIO3_26 (gpio122), latched active-high (INT_PIN_CFG=0x20), cleared by reading data
# Usage: python /tmp/mpu_att.py [sample_count]  (default 200, print every 10th)
import fcntl, math, os, struct, sys, time

I2C_BUS = '/dev/i2c-1'
ADDR = 0x68
I2C_SLAVE = 0x0703
GPIO_PATH = '/sys/class/gpio/gpio122'
G = 16384.0          # accel LSB/g at +/-2g
GYRO_LSB = 65.5      # gyro LSB/(deg/s) at +/-500dps
D2R = math.pi / 180.0
R2D = 180.0 / math.pi
ALPHA = 0.98


def gpio_write(path, s):
    f = open(path, 'w')
    f.write(s)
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
    raw = reg_r(fd, 0x3B, 14)   # reading data registers clears DATA_RDY_INT
    if len(raw) != 14:
        raise IOError('short I2C read: %d' % len(raw))
    return struct.unpack('>7h', raw)


def main():
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 200

    if not os.path.exists(GPIO_PATH):
        gpio_write('/sys/class/gpio/export', '122')
    gpio_write(GPIO_PATH + '/direction', 'in')
    gpio_write(GPIO_PATH + '/edge', 'none')

    fd = os.open(I2C_BUS, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, ADDR)

    reg_w(fd, 0x6B, 0x80)      # reset
    time.sleep(0.15)
    reg_w(fd, 0x6B, 0x01)      # wake, gyro Y as clock reference
    reg_w(fd, 0x1A, 0x00)      # DLPF 260 Hz
    reg_w(fd, 0x19, 0x3F)      # 8kHz/(1+63) = 125 Hz data rate
    reg_w(fd, 0x1B, 0x08)      # gyro +/-500 dps
    reg_w(fd, 0x1C, 0x00)      # accel +/-2 g
    reg_w(fd, 0x37, 0x30)      # INT: latch + clear-on-any-read, push-pull, active high
    reg_w(fd, 0x38, 0x01)      # DATA_RDY_EN

    vfd = os.open(GPIO_PATH + '/value', os.O_RDONLY)
    os.lseek(vfd, 0, os.SEEK_SET)
    if os.read(vfd, 1).strip() == '1':
        sample(fd)             # clear a pending interrupt

    # ---- gyro bias calibration (keep module still) ----
    N = 150
    bx = by = bz = 0.0
    for i in range(N):
        if not int_pending(vfd):
            print 'INT timeout during calibration'
            break
        _, _, _, gx, gy, gz, _ = sample(fd)
        bx += gx; by += gy; bz += gz
    bx /= N; by /= N; bz /= N
    print 'gyro bias (raw): %.1f %.1f %.1f  (keep module still during cal)' % (bx, by, bz)

    # ---- initialize attitude from gravity vector ----
    roll = pitch = yaw = 0.0
    if int_pending(vfd):
        ax, ay, az, _, _, _, _ = sample(fd)
        axn, ayn, azn = ax / G, ay / G, az / G
        roll = math.atan2(ayn, azn)
        pitch = math.atan2(-axn, math.sqrt(ayn * ayn + azn * azn))

    # ---- complementary filter ----
    last = time.time()
    for i in range(total):
        if not int_pending(vfd):
            print 'INT timeout'
            break
        now = time.time()
        dt = now - last
        last = now
        if dt <= 0 or dt > 0.25:
            dt = 1.0 / 125.0
        ax, ay, az, gx, gy, gz, _ = sample(fd)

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

        if i % 10 == 0:
            print 'roll=%7.2f  pitch=%7.2f  yaw=%7.2f  (deg, dt=%.3f)' % (
                roll * R2D, pitch * R2D, yaw * R2D, dt)

    os.close(vfd)
    os.close(fd)


if __name__ == '__main__':
    main()
