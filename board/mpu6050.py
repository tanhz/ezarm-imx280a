#!/usr/bin/env python
# MPU6050 (GY-521) on EasyARM i.MX280A: I2C1 (/dev/i2c-1) @ 0x68, INT -> GPIO3_26 (gpio122)
import fcntl, os, select, struct, time

I2C_BUS = '/dev/i2c-1'
ADDR    = 0x68
I2C_SLAVE = 0x0703
GPIO_PATH = '/sys/class/gpio/gpio122'


def i2c_open():
    fd = os.open(I2C_BUS, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, ADDR)
    return fd


def reg_w(fd, reg, val):
    os.write(fd, chr(reg) + chr(val))


def reg_r(fd, reg, n=1):
    os.write(fd, chr(reg))
    return os.read(fd, n)


def gpio_write(path, s):
    f = open(path, 'w')
    f.write(s)
    f.close()


def main():
    # --- GPIO interrupt line ---
    if not os.path.exists(GPIO_PATH):
        gpio_write('/sys/class/gpio/export', '122')
    gpio_write(GPIO_PATH + '/direction', 'in')
    gpio_write(GPIO_PATH + '/edge', 'rising')

    fd = os.open(I2C_BUS, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, ADDR)

    who = ord(reg_r(fd, 0x75)[0])
    print 'WHO_AM_I = 0x%02x' % who

    reg_w(fd, 0x6B, 0x80)      # reset
    time.sleep(0.15)
    reg_w(fd, 0x6B, 0x01)      # wake, CLKSEL = gyro Y reference
    reg_w(fd, 0x1A, 0x00)      # DLPF 260 Hz
    reg_w(fd, 0x19, 0x07)      # sample rate divider -> 125 Hz
    reg_w(fd, 0x1B, 0x08)      # gyro +/-500 dps
    reg_w(fd, 0x1C, 0x00)      # accel +/-2 g
    reg_w(fd, 0x37, 0x00)      # INT: push-pull, active-high, level
    reg_w(fd, 0x38, 0x01)      # enable DATA_RDY_EN

    print 'configured; waiting for INT (5 samples)...'
    valfd = os.open(GPIO_PATH + '/value', os.O_RDONLY)
    os.lseek(valfd, 0, os.SEEK_SET)
    os.read(valfd, 1)          # consume current level

    n = 0
    while n < 5:
        r, _, _ = select.select([valfd], [], [], 3.0)
        if not r:
            print 'timeout waiting INT'
            break
        os.lseek(valfd, 0, os.SEEK_SET)
        v = os.read(valfd, 1).strip()
        if v != '1':
            continue
        raw = reg_r(fd, 0x3B, 14)   # reading clears DATA_RDY_INT
        if len(raw) != 14:
            print 'short read', len(raw)
            break
        ax, ay, az, gx, gy, gz, tmp = struct.unpack('>7h', raw)
        print 'INT #%d: A=%.3f %.3f %.3f g | G=%.1f %.1f %.1f dps | T=%.1f C' % (
            n + 1, ax / 16384.0, ay / 16384.0, az / 16384.0,
            gx / 65.5, gy / 65.5, gz / 65.5, tmp / 340.0 + 36.53)
        n += 1

    os.close(valfd)
    os.close(fd)


if __name__ == '__main__':
    main()
