# Supermaret_F103C8 — 基于 STM32 的超市安防系统（V0.1）

> **English Summary**: A desktop supermarket anti-theft prototype built on **STM32F103C8T6** (HSI 8 MHz, STM32Cube HAL). The V0.1 firmware integrates an infrared passage sensor, a magnetic reed switch (simulating EAS tags), an SG90 servo (simulating an exit gate), onboard LED + active buzzer alarm, and a 0.96" I²C SSD1306 OLED display under a non-blocking 4-state machine (`SYS_IDLE`, `SYS_PASS`, `SYS_WARNING`, `SYS_RESET`).

---

## 1. 项目简介

本项目为面向零售出口防盗场景的嵌入式桌面原型系统，核心目标是区分**顾客正常通行**与**携带未拆除磁性防盗标签的商品通行**：
- **仅红外检测到物体（无磁性标签）**：系统判定为正常通行，SG90 舵机由 `30°` 转至 `90°` 模拟开闸放行，物体离开并稳定 `1 s` 后自动回位关闸。
- **红外与磁簧开关同时有效（带磁性标签）**：系统判定为异常报警，舵机保持或立即收回 `30°` 关闭位，同步启动蓝灯与有源蜂鸣器声光报警，并累计单次报警次数。

详细运行逻辑请参阅 [docs/V0.1_运行逻辑说明.md](docs/V0.1_运行逻辑说明.md)。

---

## 2. 硬件清单

| 类别 | 器件 / 型号 | 说明 |
| :--- | :--- | :--- |
| 主控芯片 | STM32F103C8T6 最小系统板 | Cortex-M3，HSI 8 MHz，64 KB Flash / 20 KB SRAM |
| 标签检测 | 两线无源干簧管门磁 + 可拆卸磁铁 | 模拟商品防盗标签检测 |
| 通行检测 | TCRT5000 红外反射模块 | 检测出口物体经过 |
| 道闸执行 | SG90 9g 舵机 | 摇臂模拟出口道闸，独立 5 V 供电并与 MCU 共地 |
| 声光提示 | 板载蓝色 LED + MH-FMD 有源蜂鸣器 | 低电平触发报警 |
| 本地显示 | 0.96 英寸 4 针 I²C OLED（SSD1306） | 128×64，7 位地址 `0x3C` |
| 调试烧录 | ST-LINK V2 + OpenOCD | SWD 三线连接（950 kHz，软件系统复位） |

---

## 3. 引脚分配

| 引脚 | 外设 / 宏定义 | 配置模式 | 连接对象与有效电平 |
| :--- | :--- | :--- | :--- |
| `PA0` | `GPIO_PIN_0` | 输入，内部上拉 | 两线无源门磁（另一端接 GND，低电平有效） |
| `PA1` | `IR_SENSOR` | 输入，内部上拉 | 红外模块数字输出 DO（低电平有效） |
| `PA8` | `TIM1_CH1` | 复用推挽，50 Hz PWM | SG90 舵机信号线（`30°`=833 μs，`90°`=1500 μs） |
| `PC13` | `LED` | 推挽输出 | 板载蓝色 LED（低电平点亮） |
| `PB5` | `BEEP` | 推挽输出 | MH-FMD 有源蜂鸣器 I/O（低电平鸣叫） |
| `PB6` | `I2C1_SCL` | 复用开漏，100 kHz | OLED 时钟线 |
| `PB7` | `I2C1_SDA` | 复用开漏，100 kHz | OLED 数据线 |
| `PA13/PA14` | `SWDIO / SWCLK` | Serial Wire | ST-LINK V2 调试下载接口 |

---

## 4. 系统运行逻辑

1. **上电初始化**：配置 8 MHz HSI 时钟、GPIO、I2C1 与 TIM1；初始化 LED 与蜂鸣器为高电平静默；启动 `TIM1_CH1` PWM 并将舵机固定于 `30°` 关闭位；上电满 `80 ms` 后初始化 OLED 并绘制待机画面。
2. **双路独立消抖**：主循环全程不使用 `HAL_Delay()`，基于 `HAL_GetTick()` 对 `PA0` 与 `PA1` 分别执行 `20 ms` 连续稳定消抖（`UpdateSensor()`），无符号时间差免疫 32 位 tick 回绕。
3. **输出与刷新节流**：
   - `SetGateAngle()` 仅在目标角度变化时调用 `Servo_SetAngle()` 更新 `TIM1` 比较寄存器。
   - `alarmCount` 与 `flowCount` 仅在进入对应状态的边沿递增一次，物体停留期间不重复累加。
   - OLED 仅在首帧启动、传感器状态变化或界面显示状态切换时刷新；屏幕离线时不阻塞主循环。

---

## 5. 四态状态机

| 状态 | 含义 | 舵机位置 | 声光报警 | 转移规则 |
| :--- | :--- | :--- | :--- | :--- |
| `SYS_IDLE` | 待机 | `30°`（关） | 关闭 | 红外有效且无磁铁 → `SYS_PASS`；红外与磁铁同时有效 → `SYS_WARNING` |
| `SYS_PASS` | 允许通行 | `90°`（开） | 关闭 | 通行中途检出磁铁 → `SYS_WARNING`；红外离开 → `SYS_RESET` |
| `SYS_WARNING` | 异常报警 | `30°`（关） | **开启** | 红外与磁铁均稳定离开 → 解除报警并进入 `SYS_RESET` |
| `SYS_RESET` | 状态恢复 | 暂保原位，满 1 s 回 `30°` | 关闭 | 持续无触发满 `1000 ms` → `SYS_IDLE`；期间再次检出物体 → 切入 `SYS_PASS` 或 `SYS_WARNING` |

---

## 6. 编译与烧录方法

### 使用 STM32CubeIDE
1. 在 **STM32CubeIDE 1.16.0** 中导入本工程目录（`File → Open Projects from File System...`）。
2. 执行 `Project → Build Project` 生成 `Debug/Supermaret_F103C8.elf`。
3. 使用工程内 [Supermaret_F103C8 Debug.cfg](Supermaret_F103C8%20Debug.cfg)（软件系统复位 `reset_config none`、950 kHz SWD）进行下载与调试。

### 命令行一键烧录（Windows）
确保 ST-LINK V2 已通过 SWDIO / SWCLK / GND 连接目标板，在工程根目录执行：
```bat
flash.bat
```
> 注：`flash.bat` 内默认指向 `D:\stm32cube\STM32CubeIDE_1.16.0\...`，若本机安装路径不同请先修改脚本内的 `PLUGINS` 变量。

---

## 7. 当前开发进度（v0.1.0）

- [x] STM32F103C8T6 最小系统、HSI 8 MHz 时钟与 SWD 软件复位烧录链路
- [x] 磁簧开关（PA0）与红外模块（PA1）20 ms 独立非阻塞消抖采集
- [x] 板载 LED（PC13）与有源蜂鸣器（PB5）声光联动报警
- [x] 0.96 英寸 SSD1306 OLED（I2C1 `0x3C`）1 KB 帧缓存驱动、按需刷新与离线容错
- [x] SG90 舵机（TIM1_CH1 / PA8，50 Hz PWM）驱动与 `Servo_SetAngle()` 角度映射
- [x] V0.1 四态非阻塞安防联调状态机（仅红外开闸、红外+磁铁关闸报警、离开延时复位）

---

## 8. 已知局限

- **无实体门板与机械限位**：当前仅使用 SG90 摇臂模拟道闸，30°/90° 为 500～2500 μs 理论映射，尚未针对实体门体进行机械角度与负载标定。
- **单开关量感知边界**：干簧管与单路红外无法区分紧贴连续通过的多件商品，也无法识别商品编码或付款状态；`COUNT` 与 `FLOW` 仅统计事件触发次数。
- **无线通信与上位机未接入**：当前版本为纯本地嵌入式闭环，尚未接入 ESP8266 无线回传或上位机监控看板。
- **未量化物理速度与距离上限**：尚未系统测定干簧管有效感应间距及高速连续通行的识别上限。

---

## 9. 后续开发路线

- **V0.2**：装配实体模型门板并完成 SG90 实机角度与 `RESET_HOLD_MS` 延时标定，评估舵机供电余量。
- **V0.3**：量化有效感应距离与高速连续通行表现，优化 OLED I²C 传输速率（如 400 kHz 快速模式或局部刷新）。
- **V0.4**：评估升级 RFID/NFC（如 RC522）替代单一磁性开关，并扩展无线通信与上位机状态监控。
