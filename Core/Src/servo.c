#include "servo.h"

static TIM_HandleTypeDef *servoTim;
static uint32_t servoChannel;

void Servo_Init(TIM_HandleTypeDef *htim, uint32_t channel)
{
  servoTim = htim;
  servoChannel = channel;
  HAL_TIM_PWM_Start(servoTim, servoChannel);
}

void Servo_SetAngle(uint8_t angle)
{
  if (angle > SERVO_MAX_ANGLE) angle = SERVO_MAX_ANGLE;
  /* TIM1 计数频率 1 MHz（1 tick = 1 us），四舍五入换算比较值 */
  uint32_t pulse = SERVO_MIN_PULSE_US +
                   ((uint32_t)angle * (SERVO_MAX_PULSE_US - SERVO_MIN_PULSE_US) + 90U) / 180U;
  __HAL_TIM_SET_COMPARE(servoTim, servoChannel, pulse);
}
