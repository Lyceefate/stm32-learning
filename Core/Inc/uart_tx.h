#ifndef INC_UART_TX_H_
#define INC_UART_TX_H_
#include <stdint.h>
#define UART_TX_MSG_SIZE 160U
#define UART_TX_QUEUE_SIZE 16U
#define UART_TX_CMD_RESERVE 2U

/* 初始化串口发送队列 */
void UART_TX_Init(void);

/* 将一条完整消息加入发送队列 */
uint8_t UART_TX_Send(const uint8_t *data, uint16_t len);

/* 处理串口发送队列 */
void UART_TX_Process(void);

/* 判断发送队列是否已完全空闲 */
uint8_t UART_TX_IsIdle(void);

/* 格式化字符串并加入发送队列 */
uint8_t UART_TX_Printf(const char *format, ...);

/* 获取发送队列剩余有效位置数量 */
uint16_t UART_TX_FreeSlots(void);

/* 串口发送统计 */
typedef struct
{
    uint32_t enqueue_ok;     /* 成功入队次数 */
    uint32_t queue_full;     /* 队列满导致的入队失败次数 */
    uint32_t format_error;   /* 格式化失败或截断次数 */
} UART_TX_Stats_t;

/* 获取串口发送统计 */
UART_TX_Stats_t UART_TX_GetStats(void);

/* 清空串口发送统计 */
void UART_TX_ResetStats(void);

#endif /* INC_UART_TX_H_ */
