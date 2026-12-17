# Supermaret_F103C8 — 基于 STM32 的超市安防监控系统（V0.3）

> **English Summary**: A complete desktop supermarket anti-theft & telemetry prototype built on **STM32F103C8T6** (HSI 8 MHz, STM32Cube HAL) and a **Python/Tkinter Windows Host Monitor (`HEPTNOVA SECURITY`)**. The system integrates an IR passage sensor, magnetic reed switch (simulating EAS tags), SG90 servo gate, LED + active buzzer alarm, 0.96" I²C SSD1306 OLED, non-blocking USART1 NDJSON telemetry (115200 8N1), and a local SQLite database with history query and CSV export.

---

## 1. 系统架构

```text
[PA0 磁簧 + PA1 红外] ──(20 ms 非阻塞消抖)──► [STM32F103C8T6 四态状态机]
                                                   ├──► PA8 SG90 舵机 (30°关 / 90°开)
                                                   ├──► PC13 蓝灯 + PB5 有源蜂鸣器
                                                   ├──► PB6/PB7 I2C1 OLED (按需刷新)
                                                   └──► PA9 USART1_TX (115200 8N1 NDJSON)
                                                               │ (USB 转 TTL)
                                                               ▼
                                          [Windows 上位机 HEPTNOVA SECURITY]
                                          ├── 串口后台读取线程 + 模拟数据模式
                                          ├── 3000 ms 心跳超时与重连检测
                                          ├── Tkinter 实时状态 / 时间 / 事件面板
                                          └── SQLite 异步持久化 + 历史筛选 + CSV 导出
```

详细文档：
- 全链路运行逻辑：[docs/系统运行逻辑说明.md](docs/系统运行逻辑说明.md)
- V0.2 串口协议规范：[docs/V0.2_串口遥测协议与运行逻辑.md](docs/V0.2_串口遥测协议与运行逻辑.md)
- V0.3 实物验收报告：[docs/V0.3_实物验收报告.md](docs/V0.3_实物验收报告.md)
- 版本变更记录：[CHANGELOG.md](CHANGELOG.md)

---

## 2. 硬件清单与引脚分配

| 引脚 | 外设 / 宏定义 | 配置模式 | 连接对象与说明 |
| :--- | :--- | :--- | :--- |
| `PA0` | `GPIO_PIN_0` | 输入，内部上拉 | 两线无源干簧管门磁（另一端接 GND，低电平有效） |
| `PA1` | `IR_SENSOR` | 输入，内部上拉 | TCRT5000 红外模块数字输出 DO（低电平有效） |
| `PA8` | `TIM1_CH1` | 复用推挽，50 Hz PWM | SG90 舵机信号线（独立 5 V 供电共地；`30°`=833 μs，`90°`=1500 μs） |
| `PA9` | `USART1_TX` | 复用推挽，115200 8N1 | 接 USB 转 TTL 模块 `RXD`（与电脑共地） |
| `PC13` | `LED` | 推挽输出 | 板载蓝色 LED（低电平点亮） |
| `PB5` | `BEEP` | 推挽输出 | MH-FMD 有源蜂鸣器 I/O（低电平鸣叫） |
| `PB6/PB7` | `I2C1_SCL / SDA` | 复用开漏，100 kHz | 0.96 英寸 SSD1306 OLED（7 位地址 `0x3C`） |
| `PA13/PA14` | `SWDIO / SWCLK` | Serial Wire | ST-LINK V2 调试烧录接口（950 kHz，软件系统复位） |

---

## 3. 串口通信协议（V0.2）

- **参数**：`115200 bps`，`8N1`，无硬件流控；单行 JSON，以 `\n` 分隔。
- **示例帧**：
  ```json
  {"event":"HEARTBEAT","uptime_ms":12500,"system":"NORMAL","tag":false,"ir":false,"alarm":false,"count":0,"flow":2,"servo":30}
  ```
- **事件类型**：`BOOT`（上电启动）、`HEARTBEAT`（每 1000 ms 心跳）、`ALARM_START`（报警开始）、`ALARM_END`（报警结束）、`STATE_CHANGE`（状态/计数变化）、`SENSOR_CHANGE`（传感器状态变化）。
- **时间规则**：STM32 仅上报 `uptime_ms` 运行毫秒数，真实日历时间戳由上位机接收时附加。

---

## 4. 上位机使用方法与数据库结构（`host_monitor/`）

### 启动上位机（Windows）
```bat
cd host_monitor
pip install -r requirements.txt
start_monitor.bat
```
- **连接实机**：插入 USB 转 TTL → 点击「刷新端口」→ 选择对应 COM 口 → 点击「连接」。
- **无硬件测试**：勾选「模拟数据模式（无需硬件）」→ 点击「连接」，并可勾选「模拟心跳中断」验证 3000 ms 超时离线与自动重连。

### SQLite 数据库结构（`host_monitor/data/security_monitor.db`）
- **`sessions` 表**：记录每次连接会话（`id`, `port`, `is_simulated`, `connected_at`, `disconnected_at`, `disconnect_reason`, `boot_time`, `boot_time_estimated`）。
- **`events` 表**：记录全部遥测帧及上位机事件（`id`, `session_id`, `received_at`, `event_type`, `uptime_ms`, `system_state`, `tag`, `ir`, `alarm`, `count`, `flow`, `servo_angle`, `note`, `raw_json`），建有时间与事件类型索引，支持历史筛选与 UTF-8-BOM CSV 导出。

---

## 5. STM32 固件编译与烧录

- **IDE 编译**：使用 STM32CubeIDE 1.16.0 导入工程目录，执行 `Build Project` 生成 `Debug/Supermaret_F103C8.elf`。
- **一键烧录**：连接 ST-LINK V2 后在工程根目录执行 `flash.bat`（采用 `reset_config none` 软件系统复位）。

---

## 6. 功能完成状态（明确区分已验证与未完成）

### 已通过实物验收的功能（v0.3.0）
- [x] STM32F103C8T6（HSI 8 MHz）核心板、SWD 软件复位烧录与本地安防闭环
- [x] 磁簧开关（PA0）与红外检测（PA1）20 ms 独立非阻塞消抖
- [x] 四态非阻塞状态机（`SYS_IDLE` / `SYS_PASS` / `SYS_WARNING` / `SYS_RESET`）及 1000 ms 恢复延时
- [x] SG90 舵机（PA8，50 Hz PWM）仅在目标角度变化时更新，摇臂模拟开/关闸
- [x] 板载 LED、有源蜂鸣器声光报警与 0.96" SSD1306 OLED 按需刷新（离线容错）
- [x] USART1（PA9，115200 8N1）512 B 环形缓冲非阻塞单行 JSON 遥测，与 OLED 共用 `SystemSnapshot`
- [x] Windows `HEPTNOVA SECURITY` 上位机：实时状态、时间信息（精确/估算启动时间、推断离线时间）、3000 ms 心跳超时与重连区分、SQLite 异步存储、历史查询、CSV 导出与模拟数据模式

### 尚未完成的功能（规划中）
- [ ] 实体门板装配与 SG90 机械角度/限位标定
- [ ] 上位机下行控制指令（远程开/关闸、计数清零、手动消音）
- [ ] 干簧管有效感应间距与高速连续通行上限量化测试
- [ ] RFID/NFC 多商品编码识别与无线（ESP8266/MQTT）云端监控
