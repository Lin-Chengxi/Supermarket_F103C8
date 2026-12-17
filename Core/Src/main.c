/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "oled.h"
#include "servo.h"
#include "telemetry.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
typedef struct
{
  uint8_t sample;
  uint8_t active;
  uint32_t changedAt;
} Sensor;
/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define SERVO_CLOSE_ANGLE   30U
#define SERVO_OPEN_ANGLE    90U
#define DEBOUNCE_MS         20U
#define RESET_HOLD_MS       1000U
#define HEARTBEAT_MS        1000U
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/
I2C_HandleTypeDef hi2c1;

TIM_HandleTypeDef htim1;

UART_HandleTypeDef huart1;

/* USER CODE BEGIN PV */
volatile uint32_t oledReady, frameCount;
volatile uint32_t alarmCount, flowCount;  /* 涓や釜璁℃暟鐙珛锛屽浣嶆竻闆? */
static Sensor tagInput, irInput;
static SystemState sysState = SYS_IDLE;
static uint8_t currentServoAngle = SERVO_CLOSE_ANGLE;
static uint32_t resetEnteredAt;
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_I2C1_Init(void);
static void MX_TIM1_Init(void);
static void MX_USART1_UART_Init(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */
/* 鍘熷鐢靛钩杩炵画绋冲畾 DEBOUNCE_MS 鎵嶅垏鎹㈢姸鎬侊紝涓よ矾鐙珛璁℃椂銆? */
static uint8_t UpdateSensor(Sensor *s, uint8_t detected, uint32_t now)
{
  if (detected != s->sample)
  {
    s->sample = detected;
    s->changedAt = now;
  }
  if (s->active == s->sample || now - s->changedAt < DEBOUNCE_MS) return 0;
  s->active = s->sample;
  return 1;
}

/* 浠呯洰鏍囪搴﹀彉鍖栨椂鏇存柊 PWM 姣旇緝鍊笺?? */
static void SetGateAngle(uint8_t angle)
{
  if (angle != currentServoAngle)
  {
    currentServoAngle = angle;
    Servo_SetAngle(angle);
  }
}

static void SetAlarmOutput(uint8_t on)
{
  GPIO_PinState level = on ? GPIO_PIN_RESET : GPIO_PIN_SET;
  HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, level);
  HAL_GPIO_WritePin(BEEP_GPIO_Port, BEEP_Pin, level);
}

static SystemSnapshot BuildSnapshot(uint32_t now)
{
  SystemSnapshot snap;
  snap.uptimeMs = now;
  snap.state = sysState;
  snap.tag = tagInput.active;
  snap.ir = irInput.active;
  snap.alarm = (sysState == SYS_WARNING) ? 1U : 0U;
  snap.count = alarmCount;
  snap.flow = flowCount;
  snap.servoAngle = currentServoAngle;
  return snap;
}

static void ShowStatus(const SystemSnapshot *snap)
{
  OLED_Clear();
  OLED_ShowString(13, 0, "HEPTNOVA SECURITY");
  OLED_ShowString(7, 2, "SYSTEM: ");
  OLED_ShowString(55, 2, Telemetry_SystemName(snap->state));
  OLED_ShowString(7, 3, snap->tag ? "TAG: DETECTED" : "TAG: NONE");
  OLED_ShowString(7, 4, snap->ir ? "IR: DETECTED" : "IR: CLEAR");
  OLED_ShowString(7, 5, snap->alarm ? "ALARM: ON" : "ALARM: OFF");
  OLED_ShowString(7, 6, "COUNT: ");
  OLED_ShowNum(49, 6, snap->count, 3);
  OLED_ShowString(7, 7, "FLOW: ");
  OLED_ShowNum(43, 7, snap->flow, 3);
  oledReady = OLED_Update() == HAL_OK;
  if (oledReady) ++frameCount;
}
/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_I2C1_Init();
  MX_TIM1_Init();
  MX_USART1_UART_Init();
  /* USER CODE BEGIN 2 */
  uint32_t powerOn = HAL_GetTick();
  uint32_t lastHeartbeatAt = powerOn;
  uint8_t displayStarted = 0;
  SetAlarmOutput(0);
  Servo_Init(&htim1, TIM_CHANNEL_1);
  currentServoAngle = SERVO_CLOSE_ANGLE;
  Servo_SetAngle(SERVO_CLOSE_ANGLE);
  Telemetry_Init(&huart1);
  {
    SystemSnapshot bootSnap = BuildSnapshot(powerOn);
    Telemetry_SendEvent("BOOT", &bootSnap);
  }
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
    uint32_t now = HAL_GetTick();
    uint8_t tag = HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_0) == GPIO_PIN_RESET;
    uint8_t ir = HAL_GPIO_ReadPin(IR_SENSOR_GPIO_Port, IR_SENSOR_Pin) == GPIO_PIN_RESET;
    uint8_t tagChanged = UpdateSensor(&tagInput, tag, now);
    uint8_t irChanged = UpdateSensor(&irInput, ir, now);
    SystemState prevState = sysState;
    uint8_t prevAlarm = (sysState == SYS_WARNING) ? 1U : 0U;
    uint32_t prevCount = alarmCount;
    uint32_t prevFlow = flowCount;

    switch (sysState)
    {
      case SYS_IDLE:
        if (irInput.active)
        {
          if (tagInput.active)
          {
            sysState = SYS_WARNING;
            SetGateAngle(SERVO_CLOSE_ANGLE);
            SetAlarmOutput(1);
            ++alarmCount;
          }
          else
          {
            sysState = SYS_PASS;
            SetGateAngle(SERVO_OPEN_ANGLE);
            SetAlarmOutput(0);
            ++flowCount;
          }
        }
        break;

      case SYS_PASS:
        if (tagInput.active)
        {
          sysState = SYS_WARNING;
          SetGateAngle(SERVO_CLOSE_ANGLE);
          SetAlarmOutput(1);
          ++alarmCount;
        }
        else if (!irInput.active)
        {
          sysState = SYS_RESET;
          resetEnteredAt = now;
        }
        break;

      case SYS_WARNING:
        if (!irInput.active && !tagInput.active)
        {
          sysState = SYS_RESET;
          SetAlarmOutput(0);
          SetGateAngle(SERVO_CLOSE_ANGLE);
          resetEnteredAt = now;
        }
        break;

      case SYS_RESET:
        if (irInput.active)
        {
          if (tagInput.active)
          {
            sysState = SYS_WARNING;
            SetGateAngle(SERVO_CLOSE_ANGLE);
            SetAlarmOutput(1);
            ++alarmCount;
          }
          else
          {
            sysState = SYS_PASS;
            SetGateAngle(SERVO_OPEN_ANGLE);
            SetAlarmOutput(0);
            ++flowCount;
          }
        }
        else if (!tagInput.active && (now - resetEnteredAt >= RESET_HOLD_MS))
        {
          sysState = SYS_IDLE;
          SetGateAngle(SERVO_CLOSE_ANGLE);
          SetAlarmOutput(0);
        }
        break;
    }

    /* 棣栨鍚姩銆佷紶鎰熷櫒鐘舵?佸彉鍖栨垨鏄剧ず鐘舵?佸彉鍖栨椂鎵嶅埛鏂? OLED锛屽睆骞曠绾挎椂涓嶉樆濉炰富娴佺▼銆? */
    SystemSnapshot snap = BuildSnapshot(now);

    uint8_t viewChanged = (snap.state != prevState) &&
                          !(prevState == SYS_RESET && snap.state == SYS_IDLE);
    uint8_t refresh = tagChanged || irChanged || viewChanged;
    if (!displayStarted && now - powerOn >= 80U)
    {
      displayStarted = 1;
      oledReady = HAL_I2C_GetState(&hi2c1) == HAL_I2C_STATE_READY && OLED_Init() == HAL_OK;
      refresh = 1;
    }
    if (refresh && oledReady) ShowStatus(&snap);

    /* 串口事件上报：按优先级发送单行 JSON，与 OLED 共用同一状态快照。 */
    if (!prevAlarm && snap.alarm)
    {
      Telemetry_SendEvent("ALARM_START", &snap);
    }
    else if (prevAlarm && !snap.alarm)
    {
      Telemetry_SendEvent("ALARM_END", &snap);
    }
    else if (snap.state != prevState || snap.count != prevCount || snap.flow != prevFlow)
    {
      Telemetry_SendEvent("STATE_CHANGE", &snap);
    }
    else if (tagChanged || irChanged)
    {
      Telemetry_SendEvent("SENSOR_CHANGE", &snap);
    }

    if (now - lastHeartbeatAt >= HEARTBEAT_MS)
    {
      lastHeartbeatAt = now;
      Telemetry_SendEvent("HEARTBEAT", &snap);
    }
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_NONE;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_HSI;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV1;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_0) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief I2C1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_I2C1_Init(void)
{

  /* USER CODE BEGIN I2C1_Init 0 */

  /* USER CODE END I2C1_Init 0 */

  /* USER CODE BEGIN I2C1_Init 1 */

  /* USER CODE END I2C1_Init 1 */
  hi2c1.Instance = I2C1;
  hi2c1.Init.ClockSpeed = 100000;
  hi2c1.Init.DutyCycle = I2C_DUTYCYCLE_2;
  hi2c1.Init.OwnAddress1 = 0;
  hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  hi2c1.Init.OwnAddress2 = 0;
  hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  if (HAL_I2C_Init(&hi2c1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN I2C1_Init 2 */

  /* USER CODE END I2C1_Init 2 */

}

/**
  * @brief TIM1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_TIM1_Init(void)
{

  /* USER CODE BEGIN TIM1_Init 0 */

  /* USER CODE END TIM1_Init 0 */

  TIM_ClockConfigTypeDef sClockSourceConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};
  TIM_OC_InitTypeDef sConfigOC = {0};
  TIM_BreakDeadTimeConfigTypeDef sBreakDeadTimeConfig = {0};

  /* USER CODE BEGIN TIM1_Init 1 */

  /* USER CODE END TIM1_Init 1 */
  htim1.Instance = TIM1;
  htim1.Init.Prescaler = 7;
  htim1.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim1.Init.Period = 19999;
  htim1.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim1.Init.RepetitionCounter = 0;
  htim1.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim1) != HAL_OK)
  {
    Error_Handler();
  }
  sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
  if (HAL_TIM_ConfigClockSource(&htim1, &sClockSourceConfig) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_Init(&htim1) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim1, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sConfigOC.OCMode = TIM_OCMODE_PWM1;
  sConfigOC.Pulse = 1500;
  sConfigOC.OCPolarity = TIM_OCPOLARITY_HIGH;
  sConfigOC.OCNPolarity = TIM_OCNPOLARITY_HIGH;
  sConfigOC.OCFastMode = TIM_OCFAST_DISABLE;
  sConfigOC.OCIdleState = TIM_OCIDLESTATE_RESET;
  sConfigOC.OCNIdleState = TIM_OCNIDLESTATE_RESET;
  if (HAL_TIM_PWM_ConfigChannel(&htim1, &sConfigOC, TIM_CHANNEL_1) != HAL_OK)
  {
    Error_Handler();
  }
  sBreakDeadTimeConfig.OffStateRunMode = TIM_OSSR_DISABLE;
  sBreakDeadTimeConfig.OffStateIDLEMode = TIM_OSSI_DISABLE;
  sBreakDeadTimeConfig.LockLevel = TIM_LOCKLEVEL_OFF;
  sBreakDeadTimeConfig.DeadTime = 0;
  sBreakDeadTimeConfig.BreakState = TIM_BREAK_DISABLE;
  sBreakDeadTimeConfig.BreakPolarity = TIM_BREAKPOLARITY_HIGH;
  sBreakDeadTimeConfig.AutomaticOutput = TIM_AUTOMATICOUTPUT_DISABLE;
  if (HAL_TIMEx_ConfigBreakDeadTime(&htim1, &sBreakDeadTimeConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM1_Init 2 */

  /* USER CODE END TIM1_Init 2 */
  HAL_TIM_MspPostInit(&htim1);

}

/**
  * @brief USART1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART1_UART_Init(void)
{

  /* USER CODE BEGIN USART1_Init 0 */

  /* USER CODE END USART1_Init 0 */

  /* USER CODE BEGIN USART1_Init 1 */

  /* USER CODE END USART1_Init 1 */
  huart1.Instance = USART1;
  huart1.Init.BaudRate = 115200;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX_RX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART1_Init 2 */

  /* USER CODE END USART1_Init 2 */

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
/* USER CODE BEGIN MX_GPIO_Init_1 */
/* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(BEEP_GPIO_Port, BEEP_Pin, GPIO_PIN_SET);

  /*Configure GPIO pin : LED_Pin */
  GPIO_InitStruct.Pin = LED_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(LED_GPIO_Port, &GPIO_InitStruct);

  /*Configure GPIO pins : PA0 IR_SENSOR_Pin */
  GPIO_InitStruct.Pin = GPIO_PIN_0|IR_SENSOR_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_INPUT;
  GPIO_InitStruct.Pull = GPIO_PULLUP;
  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /*Configure GPIO pin : BEEP_Pin */
  GPIO_InitStruct.Pin = BEEP_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(BEEP_GPIO_Port, &GPIO_InitStruct);

/* USER CODE BEGIN MX_GPIO_Init_2 */
/* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
