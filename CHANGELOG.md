# Changelog

本项目版本变更记录遵循语义化版本规范。

## [v1.0.0] - 2026-12-19

### Milestone (MVP 正式版)
- **HEPTNOVA SECURITY 超市安防系统 V1.0.0 MVP 正式发布**：整合 `v0.1.0`～`v0.5.0` 全链路能力，完成 STM32F103C8T6 嵌入式闭环、实体门机械联动（90° 关门 / 30° 逆时针开门）、USART1 单行 JSON 遥测、Windows 桌面监控上位机（SQLite + 断网续传 + 默认心跳日志过滤）、阿里云 FastAPI + SQLite 云端后端及 `https://www.heptnova.com/security-monitor.html` 监控子页面端到端验收。

## [v0.5.0] - 2026-12-19

### Added
- 新增云端数据同步后端 `cloud_server/`（FastAPI + SQLite WAL），实现读写分离鉴权（`X-Device-API-Key` 与 `Bearer VIEWER_ACCESS_TOKEN`）、按 `event_id` 严格去重、`HEARTBEAT` 在线状态更新、滑动窗口限流与 UTF-8-BOM CSV 导出。
- 新增响应式云端安防监控页面 `web_frontend/security-monitor.html`（与 `www.heptnova.com` 一致的 Frutiger Aero 视窗风格），支持身份验证、实时 KPI、14 日通行/报警趋势图、历史筛选与 CSV 导出（只读监控，不含远程控制）。
- 升级 Windows 上位机 `host_monitor/`：新增可独立关闭的非阻塞后台同步模块 `cloud_sync.py`、本地 SQLite 持久化待上传队列 `cloud_queue`（断网续传与自动补传）、手动导入本地历史、模拟数据防上传拦截，以及事件日志「隐藏 HEARTBEAT 心跳」默认过滤开关。
- 新增 V0.5 专题文档：`docs/V0.5_API_SPEC.md`、`docs/V0.5_BAOTA_DEPLOY_AND_SECURITY.md`、`docs/V0.5_TEST_REPORT.md` 与端到端测试脚本 `cloud_server/test_v05_e2e.py`。
- 完成阿里云宝塔面板后端部署、`www.heptnova.com` HTTPS 反向代理及整机云端联合验收。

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
