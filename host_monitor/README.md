# HEPTNOVA SECURITY — V0.3 Windows 上位机监控系统

基于 Python 3（`tkinter` + `pyserial` + `sqlite3`）开发的桌面监控上位机，对接 STM32F103C8T6 V0.2 串口单行 JSON 遥测协议（`115200 8N1`）。

## 1. 快速启动

```bat
:: 安装依赖（仅需一次）
pip install -r requirements.txt

:: 双击或在命令行启动
start_monitor.bat
```

无 STM32 硬件时，可直接在界面勾选 **「模拟数据模式（无需硬件）」** 后点击 **「连接」** 测试全部状态、事件日志、心跳中断超时与数据库导出功能。

## 2. 目录结构

```text
host_monitor/
├── app.py              # HEPTNOVA SECURITY 桌面主界面与状态/在线逻辑
├── protocol.py         # V0.2 单行 JSON 协议解析与异常帧容错
├── serial_worker.py    # 非阻塞串口后台读取线程与模拟数据线程
├── storage.py          # SQLite 后台异步写库、历史查询与 CSV 导出
├── test_monitor.py     # 本地自动化单元测试脚本
├── requirements.txt    # 依赖清单（pyserial）
├── start_monitor.bat   # Windows 一键启动脚本
└── data/               # 运行时自动生成的 SQLite 数据库（已加入 .gitignore）
```

## 3. 数据库结构（`data/security_monitor.db`）

- **`sessions` 表**：记录每次连接会话（`id`, `port`, `is_simulated`, `connected_at`, `disconnected_at`, `disconnect_reason`, `boot_time`, `boot_time_estimated`）。
- **`events` 表**：记录全部遥测帧及上位机生命周期事件（`id`, `session_id`, `received_at`, `event_type`, `uptime_ms`, `system_state`, `tag`, `ir`, `alarm`, `count`, `flow`, `servo_angle`, `note`, `raw_json`），并建立时间与事件类型索引。

## 4. 在线检测与时间戳规则

- STM32 仅提供 `uptime_ms` 运行时长，所有日历时间均由电脑接收瞬间追加。
- 收到 `BOOT` 时记录精确启动时间；中途连接已启动设备时按 `接收时间 - uptime_ms` 估算并明确标注 `（估算）`。
- 连续 **3000 ms** 未收到有效帧时判定为 **心跳超时离线**，记录推断离线时间（`最后通信时间 + 3 s`），不武断认定设备断电；与 **用户主动断开**、**设备重新连接** 明确区分。
