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
  mpu_stream.py         姿态数据 UDP 上报（常驻服务）
  S85mpustream          开机自启 init 脚本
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
