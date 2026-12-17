# Changelog

本项目版本变更记录遵循语义化版本规范。

## [v0.3.0] - 2026-12-16

### Added
- 新增独立 Windows 上位机监控系统 `host_monitor/`（标题 `HEPTNOVA SECURITY`，基于 Python 3 + `tkinter`/`ttk` + `pyserial` + `sqlite3`）。
- 支持 COM 端口自动扫描、手动选择、连接/断开管理、实时状态面板、时间信息面板与事件日志表。
- 新增 3000 ms 心跳超时离线检测，明确区分设备启动（`BOOT`）、超时后恢复（`RECONNECTED`）、心跳超时（`HEARTBEAT_TIMEOUT`）与用户主动断开（`USER_DISCONNECT`），支持中途接入时按 `uptime_ms` 估算启动时间并标注 `(估算)`。
- 新增 SQLite 后台异步持久化（`sessions` 与 `events` 表，保留电脑接收时间戳与原始 JSON），支持按事件类型与日期筛选历史及 UTF-8-BOM CSV 导出。
- 新增模拟数据模式（含模拟心跳中断测试）与本地自动化单元测试脚本 `host_monitor/test_monitor.py`。
- 新增 `host_monitor/requirements.txt`、`host_monitor/start_monitor.bat`（Windows CRLF）与 `host_monitor/README.md`。
- 新增 `docs/V0.3_实物验收报告.md`、`docs/系统运行逻辑说明.md` 与 `CHANGELOG.md`。
- 补充纳入 `Drivers/STM32F1xx_HAL_Driver` 中的 HAL UART 驱动源码与头文件，并更新 `.gitignore` 排除 SQLite 数据库、缓存与日志。

## [v0.2.0] - 2026-12-16

### Added
- 新增 `USART1`（PA9，115200 8N1）非阻塞中断发送串口遥测模块（`Core/Inc/telemetry.h`、`Core/Src/telemetry.c`），采用 512 字节环形发送缓冲。
- 实现 `BOOT`、1000 ms `HEARTBEAT`、`STATE_CHANGE`、`SENSOR_CHANGE`、`ALARM_START`、`ALARM_END` 单行 JSON 协议。
- 引入共享状态快照 `SystemSnapshot`，串口遥测与 OLED 本地显示共用同一数据源。
- 新增 `docs/V0.2_串口遥测协议与运行逻辑.md`。

## [v0.1.0] - 2026-12-16

### Added
- 完成 STM32F103C8T6（HSI 8 MHz）超市安防桌面原型 V0.1 联调。
- 集成 PA0 磁簧开关、PA1 红外检测（双路 20 ms 独立非阻塞消抖）、PC13 蓝灯、PB5 有源蜂鸣器、PB6/PB7 SSD1306 OLED 与 PA8 SG90 舵机（TIM1_CH1 50 Hz PWM）。
- 实现四态非阻塞状态机（`SYS_IDLE` / `SYS_PASS` / `SYS_WARNING` / `SYS_RESET`）及 1000 ms 状态恢复延时。
- 新增 `README.md`、`.gitignore`、`flash.bat` 与 `docs/V0.1_运行逻辑说明.md`。
