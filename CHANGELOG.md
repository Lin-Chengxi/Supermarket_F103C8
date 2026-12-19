# Changelog

本项目版本变更记录遵循语义化版本规范。

## [v0.4.0] - 2026-12-19

### Changed
- 完成实体门与 SG90 舵机机械联动校准，将关门位定为 `90°`（1500 μs）、开门位定为 `30°`（833 μs，仅红外触发时逆时针旋转 `60°` 开门），避免触及 `0°` 机械限位并消除上电回位抖动。
- 同步更新上位机 `host_monitor/app.py`（`servo < 60` 判定为开闸、`>= 60` 判定为关闸）及 `host_monitor/serial_worker.py` 模拟模式角度参数，确保软硬件完全一致。
- 完善最终归档文档：更新 `README.md`、`CHANGELOG.md`、`.gitignore`，新增标准化技术文档 `docs/HARDWARE.md`、`docs/SYSTEM_LOGIC.md`、`docs/COMMUNICATION_PROTOCOL.md` 与 `docs/TEST_REPORT.md`。

### Verified
- 实体门机械联动、正常通行自动开门/延时关门、异常通行关门报警及上位机全链路整机功能验收通过。

## [v0.3.0] - 2026-12-16

### Added
- 新增独立 Windows 上位机监控系统 `host_monitor/`（`HEPTNOVA SECURITY`，Python 3 + `tkinter`/`ttk` + `pyserial` + `sqlite3`）。
- 支持 COM 口扫描、实时状态与时间面板、3000 ms 心跳超时推断离线与重连区分、SQLite 异步持久化、按事件/日期历史查询、UTF-8-BOM CSV 导出与无硬件模拟模式。

## [v0.2.0] - 2026-12-16

### Added
- 新增 `USART1`（PA9，115200 8N1）512 B 环形缓冲非阻塞中断发送遥测模块（`Core/Inc/telemetry.h`、`Core/Src/telemetry.c`），支持 `BOOT`、`HEARTBEAT`、`ALARM_START`、`ALARM_END`、`STATE_CHANGE`、`SENSOR_CHANGE` 单行 JSON 协议。
- 引入共享状态快照 `SystemSnapshot`，OLED 显示与串口遥测共用单一数据源。

## [v0.1.0] - 2026-12-16

### Added
- 完成 STM32F103C8T6（HSI 8 MHz）嵌入式安防控制系统：PA0 磁簧、PA1 红外（20 ms 独立非阻塞消抖）、PC13 蓝灯、PB5 蜂鸣器、PB6/PB7 SSD1306 OLED、PA8 SG90 舵机与四态非阻塞状态机。
