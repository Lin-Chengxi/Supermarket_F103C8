#include "oled.h"
#include "oled_font.h"
#include <string.h>

extern I2C_HandleTypeDef hi2c1;
#define OLED_ADDR (0x3C << 1)  /* HAL 使用左移一位后的地址 */
static uint8_t pixels[8][128];

/* 控制字节 0x00 发送命令，0x40 发送显存数据。 */
static HAL_StatusTypeDef Send(uint8_t control, uint8_t *data, uint16_t size)
{
  return HAL_I2C_Mem_Write(&hi2c1, OLED_ADDR, control, I2C_MEMADD_SIZE_8BIT,
                           data, size, 25);
}

HAL_StatusTypeDef OLED_Init(void)
{
  uint8_t init[] = {
    0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
    0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
  };
  if (HAL_I2C_IsDeviceReady(&hi2c1, OLED_ADDR, 2, 10) != HAL_OK)
    return HAL_ERROR;
  return Send(0x00, init, sizeof init);
}

void OLED_Clear(void)
{
  memset(pixels, 0, sizeof pixels);
}

void OLED_ShowChar(uint8_t x, uint8_t page, char ch)
{
  if (page >= 8 || x > 122) return;
  if (ch < ' ' || ch > '~') ch = '?';
  memcpy(&pixels[page][x], font5x7[ch - ' '], 5);
  pixels[page][x + 5] = 0;
}

void OLED_ShowString(uint8_t x, uint8_t page, const char *text)
{
  while (*text && x <= 122)
  {
    OLED_ShowChar(x, page, *text++);
    x += 6;
  }
}

void OLED_ShowNum(uint8_t x, uint8_t page, uint32_t value, uint8_t width)
{
  char digits[10];
  uint8_t n = 0;
  do {
    digits[n++] = '0' + value % 10;
    value /= 10;
  } while (value);
  while (width > n && x <= 122)
  {
    OLED_ShowChar(x, page, '0');
    x += 6;
    --width;
  }
  while (n && x <= 122)
  {
    OLED_ShowChar(x, page, digits[--n]);
    x += 6;
  }
}

HAL_StatusTypeDef OLED_Update(void)
{
  /* SSD1306 页寻址，每次定位到该页的第 0 列。 */
  for (uint8_t page = 0; page < 8; ++page)
  {
    uint8_t pos[] = {0xB0 | page, 0x00, 0x10};
    if (Send(0x00, pos, sizeof pos) != HAL_OK ||
        Send(0x40, pixels[page], 128) != HAL_OK)
      return HAL_ERROR;
  }
  return HAL_OK;
}
