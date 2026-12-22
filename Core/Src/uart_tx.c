#include "uart_tx.h"
#include <stdatomic.h>
#include <string.h>
#include "main.h"
#include <stdio.h>
#include <stdarg.h>

/* USART1 串口句柄 */
extern UART_HandleTypeDef huart1;

typedef struct
{
    uint8_t data[UART_TX_MSG_SIZE];  /* 保存消息内容 */
    uint16_t len;                    /* 保存有效字节数 */

} TxMessage_t;
typedef struct
{
    TxMessage_t queue[UART_TX_QUEUE_SIZE]; /* 保存完整消息 */
    uint16_t head;                         /* 写入索引 */
    uint16_t tail;                         /* 读取索引 */

} TxQueue_t;
/* 串口发送状态 */
typedef enum
{
    TX_IDLE = 0,    /* 空闲，可以启动发送 */
    TX_SENDING,     /* 发送任务进行中 */
    TX_DONE         /* 发送完成，等待主循环释放消息 */
} TxState_t;
/* 串口发送队列 */
static TxQueue_t tx_queue;

/* 当前发送状态 */
static atomic_uint tx_state = TX_IDLE;

/* 串口发送统计 */
static UART_TX_Stats_t tx_stats;

/* 初始化函数 */
void UART_TX_Init(void)
{
    tx_queue.head = 0U;
    tx_queue.tail = 0U;
    atomic_store(&tx_state, TX_IDLE);
    UART_TX_ResetStats();
}

/* 判空函数 */
static uint8_t UART_TX_IsEmpty(void)
{
    return tx_queue.head == tx_queue.tail;
}

/* 判满函数 */
static uint8_t UART_TX_IsFull(void)
{
    uint16_t next = (tx_queue.head + 1U) % UART_TX_QUEUE_SIZE;

    return next == tx_queue.tail;
}

/* 消息入队函数 */
uint8_t UART_TX_Send(const uint8_t *data, uint16_t len)
{
    if (data == NULL || len == 0U || len > UART_TX_MSG_SIZE)
    {
        return 0;
    }
    if (UART_TX_IsFull())
    {
        tx_stats.queue_full++;
        return 0;
    }
    TxMessage_t *msg = &tx_queue.queue[tx_queue.head];
    memcpy(msg->data, data, len);
    msg->len = len;
    tx_queue.head = (tx_queue.head + 1U) % UART_TX_QUEUE_SIZE;
    tx_stats.enqueue_ok++;
    return 1;
}

/* 处理串口发送队列 */
void UART_TX_Process(void)
{
    unsigned int state = atomic_load(&tx_state);

    /* 处理发送完成的消息 */
    if (state == TX_DONE)
    {
        tx_queue.tail = (tx_queue.tail + 1U) % UART_TX_QUEUE_SIZE;
        atomic_store(&tx_state, TX_IDLE);
        state = TX_IDLE;
    }
    /* 空闲且队列非空，尝试启动DMA发送 */
    if (state == TX_IDLE && !UART_TX_IsEmpty())
    {
        TxMessage_t *msg = &tx_queue.queue[tx_queue.tail];
        atomic_store(&tx_state, TX_SENDING);
        if (HAL_UART_Transmit_DMA(&huart1, msg->data, msg->len) != HAL_OK)
        {
            atomic_store(&tx_state, TX_IDLE);
        }
    }
}

/* USART发送完成回调函数 */
void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart)
{
    if (huart->Instance == USART1 && tx_state == TX_SENDING)
    {
        atomic_store(&tx_state, TX_DONE);
    }
}

/* 判断发送队列是否已完全空闲 */
uint8_t UART_TX_IsIdle(void)
{
    return UART_TX_IsEmpty() &&
           atomic_load(&tx_state) == TX_IDLE;
}

/* 格式化字符串并加入发送队列 */
uint8_t UART_TX_Printf(const char *format, ...)
{
    if (format == NULL)
    {
        return 0;
    }
    char tmp_msg[UART_TX_MSG_SIZE + 1U];
    va_list args;
    va_start(args, format);
    int len = vsnprintf(tmp_msg, sizeof(tmp_msg), format, args);
    va_end(args);
    if (len < 0 || len >= (int)sizeof(tmp_msg))
    {
       tx_stats.format_error++;
       return 0;
    }
    return UART_TX_Send((const uint8_t *)tmp_msg, (uint16_t)len);
}

uint16_t UART_TX_FreeSlots(void)
{
    uint16_t used = (tx_queue.head + UART_TX_QUEUE_SIZE - tx_queue.tail)
                    % UART_TX_QUEUE_SIZE;

    return UART_TX_QUEUE_SIZE - 1U - used;
}

UART_TX_Stats_t UART_TX_GetStats(void)
{
    return tx_stats;
}

void UART_TX_ResetStats(void)
{
    tx_stats = (UART_TX_Stats_t){0};
}
