# HEPTNOVA SECURITY — 基于 STM32 的超市安防系统

> **当前正式版本**：`V1.0.0`（MVP Release，Git Tag: `v1.0.0`）　｜　**整机与云端联合验收日期**：`2026-12-19`
>
> **English Summary**: **HEPTNOVA SECURITY** is a desktop supermarket anti-theft & telemetry prototype built on **STM32F103C8T6** (HSI 8 MHz, STM32Cube HAL) and a **Python/Tkinter Windows Host Monitor**. It integrates magnetic tag sensing, infrared passage detection, LED + active buzzer alarms, a 0.96" I²C SSD1306 OLED, an SG90 servo-driven physical exit door, non-blocking USART1 NDJSON telemetry (`115200 8N1`), and SQLite historical storage with CSV export.

---

## 1. 系统架构

```text
[PA0 磁簧开关 + PA1 红外模块] ──(20 ms 独立非阻塞消抖)──► [STM32F103C8T6 四态状态机]
                                                              ├──► PA8 SG90 舵机 + 实体门 (90°关 / 30°逆时针开)
                                                              ├──► PC13 蓝灯 + PB5 有源蜂鸣器
                                                              ├──► PB6/PB7 I2C1 OLED (按需刷新 + 离线容错)
                                                              └──► PA9 USART1_TX (115200 8N1 单行 JSON)
                                                                         │ (USB 转 TTL)
                                                                         ▼
                                                     [Windows 上位机 HEPTNOVA SECURITY]
                                                     ├── 非阻塞串口后台读取线程 + 无硬件模拟模式
                                                     ├── 3000 ms 心跳超时推断离线与自动重连检测
                                                     ├── Tkinter 实时状态 / 时间信息 / 事件日志面板
                                                     └── SQLite WAL 异步存储 + 历史筛选 + CSV 导出
```

项目专题文档：
- 硬件电路与引脚手册：[docs/HARDWARE.md](docs/HARDWARE.md)
- 系统运行逻辑说明：[docs/SYSTEM_LOGIC.md](docs/SYSTEM_LOGIC.md)
- 串口通信协议规范：[docs/COMMUNICATION_PROTOCOL.md](docs/COMMUNICATION_PROTOCOL.md)
- 测试与验收报告：[docs/TEST_REPORT.md](docs/TEST_REPORT.md)
- V0.5 云端 API 规范：[docs/V0.5_API_SPEC.md](docs/V0.5_API_SPEC.md)
- V0.5 宝塔部署与安全指南：[docs/V0.5_BAOTA_DEPLOY_AND_SECURITY.md](docs/V0.5_BAOTA_DEPLOY_AND_SECURITY.md)
- V0.5 端到端测试报告：[docs/V0.5_TEST_REPORT.md](docs/V0.5_TEST_REPORT.md)
- 版本变更记录：[CHANGELOG.md](CHANGELOG.md)

---

## 2. 硬件清单与实际引脚分配

| 引脚 | 外设 / 代码宏 | 配置模式 | 连接对象与参数 |
| :--- | :--- | :--- | :--- |
| `PA0` | `GPIO_PIN_0` | 输入，内部上拉 | 两线无源干簧管门磁（另一端接 GND，低电平有效＝检出磁性标签） |
| `PA1` | `IR_SENSOR` | 输入，内部上拉 | TCRT5000 红外模块数字输出 DO（低电平有效＝检出物体） |
| `PA8` | `TIM1_CH1` | 复用推挽，50 Hz PWM | SG90 舵机信号线（独立 5 V 共地；`90°`=1500 μs 关门，`30°`=833 μs 逆时针开门） |
| `PA9` | `USART1_TX` | 复用推挽，115200 8N1 | 接 USB 转 TTL 模块 `RXD`（与电脑共地） |
| `PA10` | `USART1_RX` | 浮空输入 | CubeMX 预留接收脚（当前单向遥测未启用） |
| `PC13` | `LED` | 推挽输出 | 板载蓝色 LED（低电平点亮） |
| `PB5` | `BEEP` | 推挽输出 | MH-FMD 有源蜂鸣器 I/O（低电平鸣叫） |
| `PB6 / PB7` | `I2C1_SCL / SDA` | 复用开漏，100 kHz | 0.96 英寸 SSD1306 OLED（128×64，7 位地址 `0x3C`） |
| `PA13 / PA14` | `SWDIO / SWCLK` | Serial Wire | ST-LINK V2 调试烧录接口（950 kHz，软件系统复位） |

---

## 3. 软件运行环境

- **STM32 固件**：STM32CubeIDE 1.16.0、STM32CubeMX 6.12.0、STM32Cube FW_F1 V1.8.7、GNU Tools for STM32 (`arm-none-eabi-gcc 12.3.rel1`)、OpenOCD `0.12.0`。
- **PC 上位机**：Windows 10/11、Python 3、`tkinter`/`ttk`、`sqlite3`（标准库）、`pyserial>=3.5`。

---

## 4. STM32 工程编译与烧录方法

1. **导入编译**：在 STM32CubeIDE 1.16.0 中选择 `File → Open Projects from File System...` 导入本工程目录，执行 `Project → Build Project` 生成 `Debug/Supermaret_F103C8.elf`。
2. **烧录下载**：使用 ST-LINK V2（三线 SWDIO/SWCLK/GND）连接目标板，在 STM32CubeIDE 中以 [Supermaret_F103C8 Debug.cfg](Supermaret_F103C8%20Debug.cfg) 下载，或在根目录执行 [flash.bat](flash.bat)（`reset_config none` 软件系统复位）。

---

## 5. 上位机启动方法

```bat
cd host_monitor
pip install -r requirements.txt
start_monitor.bat
```
- **实机连接**：接上 USB 转 TTL → 点击「刷新端口」→ 选择 COM 口 → 点击「连接」。
- **无硬件模拟**：勾选「模拟数据模式（无需硬件）」→ 点击「连接」，可完整测试状态切换、报警记录、3000 ms 心跳超时、重连与 CSV 导出。

---

## 6. 正常通行与异常报警逻辑

- **待机（`SYS_IDLE`）**：实体门保持在 `90°`（1500 μs）关闭位，蓝灯灭、蜂鸣器静音，OLED 显示 `SYSTEM: NORMAL`。
- **正常通行（`SYS_PASS`）**：仅红外（`PA1`）检测到物体且磁簧（`PA0`）未检出标签 → 舵机逆时针转至 `30°`（833 μs）自动开门，`flowCount` 加一；物体离开后进入 `SYS_RESET`，持续稳定 `1000 ms` 后自动回位 `90°` 关门。
- **异常报警（`SYS_WARNING`）**：红外与磁簧同时有效（或正常通行中途检出磁性标签）→ 舵机保持或立即收回 `90°` 关门，启动蓝灯与蜂鸣器报警，`alarmCount` 仅在进入异常时加一；物体离开且两路传感器稳定复位后解除报警并经 `SYS_RESET` 恢复待机。

---

## 7. 串口通信协议摘要

采用 `115200 8N1` 单行 JSON（NDJSON，`\n` 分隔），详见 [docs/COMMUNICATION_PROTOCOL.md](docs/COMMUNICATION_PROTOCOL.md)：
```json
{"event":"HEARTBEAT","uptime_ms":12500,"system":"NORMAL","tag":false,"ir":false,"alarm":false,"count":0,"flow":2,"servo":90}
```
- **下位机事件**：`BOOT`、`HEARTBEAT`（1000 ms）、`ALARM_START`、`ALARM_END`、`STATE_CHANGE`、`SENSOR_CHANGE`。
- **上位机连接管理事件**：`RECONNECTED`、`HEARTBEAT_TIMEOUT`、`USER_DISCONNECT`、`SERIAL_ERROR`、`PARSE_ERROR`。

---

## 8. 项目目录结构

```text
Supermaret_F103C8/
├── .gitignore
├── .project / .cproject / .settings/
├── README.md
├── CHANGELOG.md
├── Supermaret_F103C8.ioc
├── STM32F103C8TX_FLASH.ld
├── Supermaret_F103C8 Debug.cfg / .launch
├── flash.bat
├── Core/
│   ├── Inc/ (main.h, oled.h, oled_font.h, servo.h, telemetry.h, ...)
│   ├── Src/ (main.c, oled.c, servo.c, telemetry.c, ...)
│   └── Startup/ (startup_stm32f103c8tx.s)
├── Drivers/ (CMSIS + STM32F1xx_HAL_Driver)
├── docs/
│   ├── HARDWARE.md
│   ├── SYSTEM_LOGIC.md
│   ├── COMMUNICATION_PROTOCOL.md
│   └── TEST_REPORT.md
└── host_monitor/
    ├── app.py
    ├── protocol.py
    ├── serial_worker.py
    ├── storage.py
    ├── test_monitor.py
    ├── requirements.txt
    ├── start_monitor.bat
    └── README.md
```

---

## 9. 已知局限与后续改进方向

- **教学模拟方案说明**：本项目的磁性标签检测（两线干簧管 + 可拆卸磁铁）为**教学模拟方案，并非商用 EAS 防盗系统**；无法区分紧贴同时经过的多件商品，也无法核验商品编码与结账状态。
- **离线时间说明**：上位机记录的**设备离线时间为根据连续 3000 ms 心跳超时推断的时间，并非精确断电时间**；通信中断不直接等同于设备断电。
- **单向串口遥测**：当前仅支持 STM32 向 PC 上报状态，尚未实现 PC 端下行远程开/关门或计数清零指令。
- **后续改进方向**：可升级 RFID/NFC（如 RC522）实现多商品编码识别、扩展上位机双向控制与无线（ESP8266/MQTT）云端接入，并进一步量化高速连续通行上限。
