# 硬件设计、引脚分配与机械联动参数（V0.4）

## 1. 核心硬件平台

- **主控 MCU**：STM32F103C8T6（ARM Cortex-M3，LQFP48，64 KB Flash，20 KB SRAM）
- **系统时钟**：片内高速 RC 振荡器 HSI `8 MHz` 直驱（`SYSCLK = HCLK = PCLK1 = PCLK2 = 8 MHz`，`FLASH_LATENCY_0`），SysTick `1 ms` 系统节拍
- **供电架构**：STM32 最小系统板 3.3 V 工作电平；SG90 舵机采用**独立 5 V 电源供电**并与 STM32、USB 转 TTL 建立可靠公共地（GND），防止舵机启动电流导致主控复位或 OLED 闪烁

## 2. 实际引脚分配表（与 `.ioc` 及源码一致）

| 引脚 | 代码宏 / 外设信号 | GPIO / 外设模式 | 外接器件 | 有效电平与说明 |
| :--- | :--- | :--- | :--- | :--- |
| `PA0` | `GPIO_PIN_0` | 输入，内部上拉 (`GPIO_PULLUP`) | 两线无源干簧管门磁 | 另一端接 GND；闭合读低电平（`GPIO_PIN_RESET`）表示检出磁性标签 |
| `PA1` | `IR_SENSOR_Pin` | 输入，内部上拉 (`GPIO_PULLUP`) | TCRT5000 红外模块 DO | 低电平（`GPIO_PIN_RESET`）表示检测到物体经过 |
| `PA8` | `TIM1_CH1` | 复用推挽 (`GPIO_MODE_AF_PP`) | SG90 舵机信号线（橙线） | 50 Hz PWM，驱动实体门模型开合 |
| `PA9` | `USART1_TX` | 复用推挽，高速 | USB 转 TTL 模块 `RXD` | 115200 bps，8N1，单向遥测输出 |
| `PA10` | `USART1_RX` | 浮空输入 | 预留 | CubeMX 默认配置，当前固件未启用接收 |
| `PC13` | `LED_Pin` | 推挽输出，低速 | 板载蓝色 LED | 低电平点亮，高电平熄灭（启动预置高静默） |
| `PB5` | `BEEP_Pin` | 推挽输出，低速 | MH-FMD 有源蜂鸣器 I/O | 低电平触发发声，高电平静音（初始化预置高） |
| `PB6` | `I2C1_SCL` | 复用开漏，高速 | 0.96 英寸 OLED `SCL` | 硬件 I²C1 标准模式 `100 kHz` |
| `PB7` | `I2C1_SDA` | 复用开漏，高速 | 0.96 英寸 OLED `SDA` | SSD1306，7 位地址 `0x3C`（HAL 左移 `0x78`） |
| `PA13 / PA14` | `SWDIO / SWCLK` | Serial Wire (`NOJTAG`) | ST-LINK V2 | 950 kHz SWD 三线烧录，采用软件系统复位 |

## 3. SG90 舵机与实体门机械联动参数（V0.4 最终实测值）

- **定时器配置（`MX_TIM1_Init`）**：
  - 时钟源：`APB2 = 8 MHz`
  - `Prescaler = 7` → 计数频率 `1 MHz`（`1 tick = 1 μs`）
  - `Counter Period = 19999` → PWM 周期 `20,000 μs`（`50 Hz`）
  - `PWM Mode = PWM mode 1`，高电平有效，默认初始脉宽 `1500 μs`（`90°`）
- **理论脉宽映射（`Core/Src/servo.c`）**：`500 ~ 2500 μs` 线性对应 `0° ~ 180°`，整数四舍五入公式：
  $$\text{CCR} = 500 + \left\lfloor \frac{\text{angle} \times 2000 + 90}{180} \right\rfloor$$
- **最终门体角度校准**：
  - **关门 / 待机 / 报警拦截位（`SERVO_CLOSE_ANGLE`）**：`90°`（`1500 μs`），与舵机物理中位及 TIM1 上电预设脉宽对齐，上电无回位抖动。
  - **开门 / 正常通行位（`SERVO_OPEN_ANGLE`）**：`30°`（`833 μs`），相对关门位**逆时针旋转 `60°`**，且远离 `0°` 机械死点，无堵转发热。

## 4. 教学模型边界说明

本系统采用两线干簧管与可拆卸磁铁模拟商品防盗标签，属于**教学模拟方案，并非商用 EAS（声磁/射频）防盗系统**。演示时需沿固定通道路径移动样品，并确保摘下的磁铁远离感应端。
