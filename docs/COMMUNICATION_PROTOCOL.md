# 串口通信协议与事件规范（V0.4）

## 1. 物理层与传输参数

| 参数 | 配置 |
| :--- | :--- |
| 硬件接口 | STM32 `PA9 (USART1_TX)` → USB 转 TTL `RXD`，共地 `GND` |
| 波特率与帧格式 | `115200 bps`，`8N1`（8 位数据、无校验、1 位停止位），无硬件流控 |
| 固件发送机制 | 512 字节环形缓冲 + `HAL_UART_Transmit_IT` 中断驱动非阻塞发送（缓冲区满时丢弃新帧，不截断已入队 JSON 行，不阻塞安防主循环） |
| 数据封装 | 单行 JSON（NDJSON / JSON Lines），以 `\n`（LF）作为消息分隔符 |

## 2. 下位机上报 JSON 格式

示例帧：
```json
{"event":"HEARTBEAT","uptime_ms":12500,"system":"NORMAL","tag":false,"ir":false,"alarm":false,"count":0,"flow":2,"servo":90}
```

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `event` | string | 事件名称（见第 3 节） |
| `uptime_ms` | uint32 | STM32 上电后的运行毫秒数（`HAL_GetTick()`）；真实日期时间由上位机附加 |
| `system` | string | 系统状态字符串：`"NORMAL"` / `"PASS"` / `"WARNING"`（与 OLED 共用） |
| `tag` | boolean | PA0 磁簧开关消抖状态（`true`=检出磁性标签） |
| `ir` | boolean | PA1 红外模块消抖状态（`true`=检出物体） |
| `alarm` | boolean | 声光报警状态（`true`=开启，`false`=关闭） |
| `count` | uint32 | 累计报警事件次数（与 OLED `COUNT` 一致） |
| `flow` | uint32 | 累计正常通行次数（与 OLED `FLOW` 一致） |
| `servo` | uint8 | 当前舵机目标角度（V0.4 实机校准：`90`=关门，`30`=逆时针开门） |

## 3. 事件类型定义

### 3.1 STM32 下位机上报事件（按发送优先级）

| 事件类型 | 触发条件 |
| :--- | :--- |
| `BOOT` | 上电初始化完成后发送一次 |
| `ALARM_START` | `alarm` 由 `false` 变为 `true`（进入 `SYS_WARNING`） |
| `ALARM_END` | `alarm` 由 `true` 变为 `false`（离开 `SYS_WARNING` 解除报警） |
| `STATE_CHANGE` | 状态机切换（如 `IDLE→PASS`、`PASS→RESET`、`RESET→IDLE`）或 `count`/`flow` 变化 |
| `SENSOR_CHANGE` | `PA0` 或 `PA1` 消抖翻转，且未触发上述更高级别事件（如待机时单触磁铁） |
| `HEARTBEAT` | 每隔 `1000 ms` 周期发送完整状态快照 |

### 3.2 PC 上位机本地连接管理事件（写入 SQLite `events` 表）

| 事件类型 | 触发条件与说明 |
| :--- | :--- |
| `HEARTBEAT_TIMEOUT` | 连续 `3000 ms` 未收到有效数据，标记设备离线并记录推断离线时间（`最后通信时间 + 3 s`，非精确断电时间） |
| `RECONNECTED` | 处于心跳超时离线状态后，重新收到有效 JSON 帧并恢复在线 |
| `USER_DISCONNECT` | 用户主动点击界面「断开」按钮或关闭窗口 |
| `SERIAL_ERROR` | 串口驱动或 USB 设备发生读写异常（如热拔出串口转换器） |
| `PARSE_ERROR` | 收到残缺 JSON、缺少必需字段或字段类型异常的坏帧，原文截断保留至 `raw_json` 供排查 |

## 4. SQLite 本地数据库表结构（`host_monitor/data/security_monitor.db`）

- **`sessions`**：`id`, `port`, `is_simulated`, `connected_at`, `disconnected_at`, `disconnect_reason`, `boot_time`, `boot_time_estimated`
- **`events`**：`id`, `session_id`, `received_at`, `event_type`, `uptime_ms`, `system_state`, `tag`, `ir`, `alarm`, `count`, `flow`, `servo_angle`, `note`, `raw_json`
