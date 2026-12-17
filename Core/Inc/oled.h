#ifndef OLED_H
#define OLED_H
#include "main.h"

HAL_StatusTypeDef OLED_Init(void);
void OLED_Clear(void);
/* x 为像素列，page 为 0 到 7 的页号，每页高 8 像素。 */
void OLED_ShowChar(uint8_t x, uint8_t page, char ch);
void OLED_ShowString(uint8_t x, uint8_t page, const char *text);
void OLED_ShowNum(uint8_t x, uint8_t page, uint32_t value, uint8_t width);
HAL_StatusTypeDef OLED_Update(void);

#endif
