#include "telemetry.h"
#include <stdio.h>
#include <string.h>

/* 512 字节环形发送缓冲，可连续缓存 3 条以上单行 JSON 事件，兼顾 20 KB SRAM 余量 */
#define TELEMETRY_TX_BUF_SIZE  512U
#define TELEMETRY_LINE_MAX     176U

static UART_HandleTypeDef *telemetryUart;
static uint8_t txBuf[TELEMETRY_TX_BUF_SIZE];
static volatile uint16_t txHead;
static volatile uint16_t txTail;
static volatile uint16_t txActiveLen;
static volatile uint8_t txBusy;

const char *Telemetry_SystemName(SystemState state)
{
  if (state == SYS_WARNING) return "WARNING";
  if (state == SYS_PASS)    return "PASS";
  return "NORMAL";
}

void Telemetry_Init(UART_HandleTypeDef *huart)
{
  telemetryUart = huart;
  txHead = 0;
  txTail = 0;
  txActiveLen = 0;
  txBusy = 0;
}

static void Telemetry_KickTx(void)
{
  uint16_t len = 0;
  uint16_t tail = 0;

  if (telemetryUart == NULL) return;

  __disable_irq();
  if (!txBusy && txHead != txTail)
  {
    tail = txTail;
    len = (txHead > tail) ? (uint16_t)(txHead - tail)
                          : (uint16_t)(TELEMETRY_TX_BUF_SIZE - tail);
    txActiveLen = len;
    txBusy = 1;
  }
  __enable_irq();

  if (len > 0U)
  {
    if (HAL_UART_Transmit_IT(telemetryUart, &txBuf[tail], len) != HAL_OK)
    {
      __disable_irq();
      txActiveLen = 0;
      txBusy = 0;
      __enable_irq();
    }
  }
}

void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart)
{
  if (telemetryUart == NULL || huart != telemetryUart) return;

  txTail = (uint16_t)((txTail + txActiveLen) % TELEMETRY_TX_BUF_SIZE);
  txActiveLen = 0;

  if (txHead != txTail)
  {
    uint16_t len = (txHead > txTail) ? (uint16_t)(txHead - txTail)
                                     : (uint16_t)(TELEMETRY_TX_BUF_SIZE - txTail);
    txActiveLen = len;
    if (HAL_UART_Transmit_IT(telemetryUart, &txBuf[txTail], len) != HAL_OK)
    {
      txActiveLen = 0;
      txBusy = 0;
    }
  }
  else
  {
    txBusy = 0;
  }
}

void Telemetry_SendEvent(const char *event, const SystemSnapshot *snap)
{
  char line[TELEMETRY_LINE_MAX];
  int n = snprintf(
      line, sizeof(line),
      "{\"event\":\"%s\",\"uptime_ms\":%lu,\"system\":\"%s\","
      "\"tag\":%s,\"ir\":%s,\"alarm\":%s,"
      "\"count\":%lu,\"flow\":%lu,\"servo\":%u}\n",
      event,
      (unsigned long)snap->uptimeMs,
      Telemetry_SystemName(snap->state),
      snap->tag ? "true" : "false",
      snap->ir ? "true" : "false",
      snap->alarm ? "true" : "false",
      (unsigned long)snap->count,
      (unsigned long)snap->flow,
      (unsigned int)snap->servoAngle);

  if (n <= 0 || (size_t)n >= sizeof(line)) return;

  uint16_t len = (uint16_t)n;
  __disable_irq();
  uint16_t used = (uint16_t)((txHead - txTail + TELEMETRY_TX_BUF_SIZE) % TELEMETRY_TX_BUF_SIZE);
  uint16_t freeSpace = (uint16_t)(TELEMETRY_TX_BUF_SIZE - 1U - used);
  if (freeSpace >= len)
  {
    for (uint16_t i = 0; i < len; ++i)
    {
      txBuf[txHead] = (uint8_t)line[i];
      txHead = (uint16_t)((txHead + 1U) % TELEMETRY_TX_BUF_SIZE);
    }
  }
  __enable_irq();

  Telemetry_KickTx();
}
