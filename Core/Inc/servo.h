#ifndef SERVO_H
#define SERVO_H

#include "main.h"

/* 500~2500 us 对应 0~180 度理论映射，实际角度待实物标定 */
#define SERVO_MIN_PULSE_US  500U
#define SERVO_MAX_PULSE_US  2500U
#define SERVO_MAX_ANGLE     180U

void Servo_Init(TIM_HandleTypeDef *htim, uint32_t channel);
void Servo_SetAngle(uint8_t angle);

#endif
