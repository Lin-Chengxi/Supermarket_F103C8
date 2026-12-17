#ifndef TELEMETRY_H
#define TELEMETRY_H

#include "main.h"

typedef enum
{
  SYS_IDLE = 0,
  SYS_PASS,
  SYS_WARNING,
  SYS_RESET
} SystemState;

/* OLED 显示与串口遥测共用同一份系统状态快照 */
typedef struct
{
  uint32_t uptimeMs;
  SystemState state;
  uint8_t tag;
  uint8_t ir;
  uint8_t alarm;
  uint32_t count;
  uint32_t flow;
  uint8_t servoAngle;
} SystemSnapshot;

const char *Telemetry_SystemName(SystemState state);
void Telemetry_Init(UART_HandleTypeDef *huart);
void Telemetry_SendEvent(const char *event, const SystemSnapshot *snap);

#endif
