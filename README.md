# ezarm-imx280a

EasyARM i.MX280A 开发板上的 MPU6050（GY-521）姿态采集、网络上报与 Web 可视化代码。

开发板厂商提供的手册、原理图、工具链和固件镜像只保留在本地，不纳入本仓库。

## 硬件连接

| GY-521 引脚 | 开发板 | 说明 |
|---|---|---|
| VCC | IDC-A (J1) 24 脚 | 3.3V 输出 |
| GND | IDC-A (J1) 23 脚 | |
| SCL | IDC-B (J2) 16 脚 | I2C1_SCL |
| SDA | IDC-B (J2) 15 脚 | I2C1_SDA |
| AD0 | GND | 地址 0x68 |
| INT | IDC-B (J2) 3 脚 | GPIO3_26，sysfs 全局号 122 |
| XDA / XCL | 悬空 | 辅助 I2C，未接磁力计 |

I2C1 板载已有上拉电阻，**不要**再给模块增加上拉。

## 网络

- 板子 eth0：`172.168.100.150/24`，网关 `172.168.100.1`，配置写在 `/etc/init.d/S40network`。
- sshd 开机自启，`root / root`。
- 数据采集后以 CSV 文本通过 UDP 发往 `172.168.100.9:9000`（约 62 Hz）。

## 目录结构

```
board/                  运行在开发板上的 Python 2.7 脚本
  mpu6050.py            读取原始数据，验证 I2C 与 INT
  mpu_attitude.py       陀螺零偏校准 + 互补滤波姿态解算
  mpu_stream.py         姿态数据 UDP 上报 + OLED 显示（常驻服务）
  ssd1306.py            SSD1306 OLED 驱动（SPI2）
  S85mpustream          开机自启 init 脚本
  patches/              内核 BSP patch（启用 SSP2）
tools/                  本机侧辅助工具
  board_serial.py       通过 CH340 串口登录板子（/dev/ttyUSB0, 115200 8N1）
  board_ssh.py          通过 SSH 登录板子（自动输入密码）
web_hmi/                PC 端上位机
  web_hmi.py            UDP 接收 + HTTP 服务（端口 18080）
  index.html            姿态仪、曲线、数值面板
```

## 快速开始

### 1. 部署板端脚本

板子的 `/tmp` 是 tmpfs，重启会清空，所以脚本放在 `/root`：

```bash
scp board/mpu_stream.py root@172.168.100.150:/root/mpu_stream.py
scp board/S85mpustream root@172.168.100.150:/etc/init.d/S85mpustream
ssh root@172.168.100.150 'chmod +x /etc/init.d/S85mpustream && /etc/init.d/S85mpustream start'
```

也可用仓库里的辅助工具（不依赖 sshpass）：

```bash
python3 tools/board_ssh.py @deploy.sh    # 文件中写多行命令
```

### 2. 启动上位机

```bash
python3 web_hmi/web_hmi.py
```

浏览器打开 <http://localhost:18080>。`web_hmi.py` 监听 UDP 9000，无需第三方依赖。

### 3. 查看原始姿态数据

```bash
python3 tools/board_ssh.py 'python /root/mpu_attitude.py 100'
```

## OLED 姿态显示（SPI2 / SSD1306）

0.96 寸 128×64 黄蓝双色 OLED（上 1/4 行黄、下 3/4 行蓝），走 i.MX28 的 **SSP2（SPI2）**，不是 J1-1~4 那组 NC 的 SSP3。驱动 IC 为 SSD1306，模块 VCC 支持 3–5.5V，这里接板子 3.3V 以匹配逻辑电平。

接线：

| OLED 引脚 | 开发板 | 说明 |
|---|---|---|
| GND | J1-23 | |
| VCC | J1-24 | 3.3V 输出 |
| D0 (SCK) | J1-15 | SSP2_SCK / GPIO2_16 |
| D1 (MOSI) | J1-16 | SSP2_MOSI / GPIO2_17 |
| CS | J1-14 | SSP2_SS0（spidev 硬件片选） |
| DC | J2-9 | GPIO3_8（sysfs gpio104） |
| RES | J2-10 | GPIO3_9（sysfs gpio105） |
| MISO | 悬空 | OLED 只写 |

### 内核 BSP 改动（必须重新编译并烧写 uImage）

厂商 BSP 默认把 i.MX280 的 SPI 指向 NC 的 SSP3，并把 SSP2 那四个脚配成 AUART2/3。仓库里 `board/patches/enable-spi2-imx280a.patch` 包含全部改动：

```bash
cd linux-2.6.35.3
patch -p1 < <repo>/board/patches/enable-spi2-imx280a.patch
export PATH=$PATH:<gcc-4.4.4>/arm-fsl-linux-gnueabi/bin
./config-kernel          # 选 3 = EasyARM-i.MX280A
make ARCH=arm CROSS_COMPILE=arm-fsl-linux-gnueabi- uImage
cp arch/arm/boot/uImage /tftpboot/uImage
```

patch 做了四件事：
1. `arch/arm/mach-mx28/device.c` — i.MX280 的 `mxs-spi` 改用 `ssp2_resources`
2. `arch/arm/mach-mx28/mx28evk_pins.c` — SPI 引脚复用切到 `PINID_SSP2_*`
3. `arch/arm/configs/EasyARM-iMX280A_defconfig` — 关掉 AUART2/AUART3
4. `kernel/timeconst.pl` — 修 `defined(@array)` 以兼容新版 Perl（否则编译失败）

编译需要 `mkimage`（`sudo apt install u-boot-tools`）和 32 位运行库（`libc6:i386`、`lib32z1`）。

### 烧写与验证

在 U-Boot 下（`upkernel` 只擦 kernel 分区，不动 rootfs）：

```
setenv ipaddr 172.168.100.150
setenv serverip 172.168.100.9
ping 172.168.100.9
run upkernel
reset
```

验证：`ls -l /dev/spidev1.0`；`dmesg | grep mxs-spi` 应显示 `at 0x80014000`（SSP2 物理地址），而不是 `0x80016000`（SSP3）；`ttyAM2/ttyAM3` 应消失。

### 显示效果

`mpu_stream.py` 启动时会初始化 OLED（失败则静默跳过，不影响 UDP 上报），每 12 个采样刷新一次：
- 黄色区（上 16 行）：`ROLL`、`PITCH`
- 蓝色区：`YAW` + 圆形人工地平仪（线段式，圆框 + 倾斜地平线 + 固定机翼）

实测刷新率约 **8 Hz**（采样约 94 Hz，UDP 约 47 Hz）。方向校正写在 `board/ssd1306.py` 的初始化命令里：`0xA1`（段重映射）+ `0xC8`（COM 扫描方向），即旋转 180° 后正放显示正确。

部署：`scp`/tftp `board/ssd1306.py` 和 `board/mpu_stream.py` 到板子 `/root/`，然后 `/etc/init.d/S85mpustream restart`。

## Windows code agent 三态灯

Web 上位机上还有一行状态灯，显示 Windows 11 上 Claude Code / WorkBuddy / Codex / Antigravity 的状态：`running`（运行中）/ `idle`（空闲）/ `approval`（等审批）。

数据流：

```
各 agent hooks -> ~/.agent-status/*.json -> Windows 采集服务 :8765
    -> 板子 agent_status.py (HTTP 拉取) -> UDP :9001 -> web_hmi.py -> 网页
```

部署步骤见 `windows/README.md`：

1. 把 `windows/write_status.ps1` 放到 `%USERPROFILE%\.agent-status\`。
2. 把 `windows/hooks/` 下四个模板的 `hooks` 对象分别合并到对应 agent 的配置文件里，并把 `C:/Users/YOU` 换成真实路径。
3. 在 Windows 上运行 `python windows/agent_status_collector.py`，放行防火墙 8765 端口。
4. 在板子上运行：
   ```bash
   python /root/agent_status.py <windows_ip> 8765 172.168.100.9
   ```
5. 打开 `http://localhost:18080`，状态灯行会显示四个工具的状态。

注意：超过 120 秒未更新会自动降级为 `idle`；Codex 新增 hooks 后必须在 CLI 里 `/hooks` 信任；Antigravity 没有审批事件，该灯不可用。

## 已知问题与踩坑记录

- `INT_PIN_CFG=0x00` 时 MPU6050 的 INT 脚只输出 50µs 脉冲，Python 抓不到；必须设 `0x37=0x20` 锁存。
- 锁存后默认要读 `INT_STATUS (0x3A)` 才清除中断；设 `0x37=0x30` 改为读任意寄存器即清。
- `SMPLRT_DIV` 的分频基准是 8 kHz 陀螺时钟，取 `0x3F` 才是 125 Hz（取 `0x07` 实际是 1 kHz）。
- 内核 2.6.35 上 sysfs GPIO 的 `select()` / `poll(POLLPRI)` 会立即返回，直接轮询 `value` 文件电平更可靠。
- 板子 Python 2.7 的 `json` 模块缺少 `hex` 编码，导入即报 `LookupError`，所以上报协议用 CSV。
- 以太网自协商可能要十几秒才 link up，网络不通时先看 `cat /sys/class/net/eth0/carrier`。
- 未接磁力计，yaw 由陀螺积分得到，会缓慢漂移。XDA/XCL 已预留。

## 环境

- 板子：Linux 2.6.35.3，Python 2.7.1，无 gcc / 交叉工具链。
- 本机：Python 3（仅用于上位机和辅助工具）。
