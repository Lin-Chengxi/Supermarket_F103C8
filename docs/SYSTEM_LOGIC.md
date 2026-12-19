# HEPTNOVA SECURITY 系统运行逻辑说明（V0.4）

## 1. 下位机运行逻辑（STM32F103C8T6）

### 1.1 上电初始化
1. 初始化 HAL、HSI `8 MHz` 时钟、GPIO、I2C1（100 kHz）、TIM1（50 Hz PWM）与 USART1（115200 8N1，NVIC 优先级 5）。
2. 初始化声光输出为静默高电平（PC13 灭、PB5 静音），启动 `TIM1_CH1` 并将舵机固定于 `90°` 关门位（`1500 μs`）。
3. 初始化 `Telemetry_Init(&huart1)` 并立即发送单次 `BOOT` 启动事件。
4. 上电满 `80 ms` 后执行 `OLED_Init()` 绘制首帧待机画面；若 OLED 离线或 I²C 无应答，`oledReady` 置 0，主循环跳过刷新，核心安防闭环不受影响。

### 1.2 双路独立非阻塞消抖
主循环全程不使用 `HAL_Delay()`，每轮基于 `now = HAL_GetTick()` 对 `PA0`（磁簧）与 `PA1`（红外）分别调用 `UpdateSensor()`：仅当原始电平连续稳定满 `20 ms`（`DEBOUNCE_MS = 20U`）时确认状态翻转；采用 32 位无符号时间差免疫 tick 回绕。

### 1.3 四态非阻塞状态机

```mermaid
stateDiagram-v2
    [*] --> SYS_IDLE : 上电初始化（门关 90°，声光关）
    SYS_IDLE --> SYS_PASS : 红外有效 && 无磁铁（门开 30°，FLOW++）
    SYS_IDLE --> SYS_WARNING : 红外有效 && 有磁铁（门关 90°，声光开，COUNT++）
    SYS_PASS --> SYS_WARNING : 通行途中检出磁铁（门关 90°，声光开，COUNT++）
    SYS_PASS --> SYS_RESET : 红外离开（暂保 30°，开始 1000 ms 计时）
    SYS_WARNING --> SYS_RESET : 红外与磁铁皆离开（解除声光，开始 1000 ms 计时）
    SYS_RESET --> SYS_IDLE : 持续无触发满 1000 ms（门回 90° 关门）
    SYS_RESET --> SYS_PASS : 1000 ms 内检出无磁铁物体（门开 30°，FLOW++）
    SYS_RESET --> SYS_WARNING : 1000 ms 内检出带磁铁物体（门关 90°，声光开，COUNT++）
```

- **舵机防重复写入**：`SetGateAngle()` 仅在目标角度变化时调用 `Servo_SetAngle()`。
- **计数防重复累加**：`alarmCount` 仅在进入 `SYS_WARNING` 的单次转换时加一；`flowCount` 仅在进入 `SYS_PASS` 时加一。
- **单一数据源**：每轮由 `BuildSnapshot(now)` 生成共享 `SystemSnapshot`，同时供 OLED `ShowStatus(&snap)` 与串口 `Telemetry_SendEvent(..., &snap)` 使用。

---

## 2. 上位机运行逻辑（`host_monitor/`）

### 2.1 多线程解耦架构
- **串口 / 模拟读取线程（`serial_worker.py`）**：独立后台线程按行读取 `pyserial` 数据流，缓冲粘包/断包并容错非 UTF-8 噪声，通过 `queue.Queue` 投递至主线程。
- **主界面线程（`app.py`）**：通过 `root.after(50, ...)` 与 `root.after(250, ...)` 非阻塞消费队列并刷新实时状态、时间信息与事件表。
- **异步写库线程（`storage.py`）**：独立后台线程将 `sessions` 与 `events` 写入 SQLite（WAL 模式），避免磁盘 I/O 卡顿界面。

### 2.2 在线检测与时间口径
- **电脑时间戳**：STM32 仅上报 `uptime_ms`，所有日期时间均由上位机接收时附加。
- **启动时间**：收到 `BOOT` 记录精确启动时间；中途连接已启动设备时按 `接收时间 - uptime_ms` 估算并明确标注 `(估算)`。
- **心跳超时与离线推断**：连续 `3000 ms` 未收到有效帧时判定为 `HEARTBEAT_TIMEOUT`，记录 `最后通信时间 + 3 s` 作为推断离线时间，**并非精确断电时间，也不直接认定设备断电**；后续恢复有效数据时记录 `RECONNECTED`；用户主动点击「断开」记录 `USER_DISCONNECT`。
- **舵机开/关闸解释**：与 V0.4 固件完全一致（`servo < 60` 显示 `开闸`，`servo >= 60` 显示 `关闸`）。
