#ifndef INC_RING_BUFFER_H_
#define INC_RING_BUFFER_H_

#include <stdint.h>
#include <stdatomic.h>
#define RING_BUFFER_SIZE 128U

/* 环形缓冲区结构体 */
typedef struct
{
    uint8_t buffer[RING_BUFFER_SIZE];  /* 数据存储区域 */

    atomic_uint head;                 /* 写入索引 */
    atomic_uint tail;                 /* 读取索引 */

} RingBuffer_t;

/* 初始化环形缓冲区 */
void RingBuffer_Init(RingBuffer_t *rb);

/* 判断缓冲区是否为空 */
int RingBuffer_IsEmpty(const RingBuffer_t *rb);

/* 判断缓冲区是否已满 */
int RingBuffer_IsFull(const RingBuffer_t *rb);

/* 写入一个字节，成功返回1，已满返回0 */
int RingBuffer_Push(RingBuffer_t *rb, uint8_t data);

/* 读取一个字节，成功返回1，空时返回0 */
int RingBuffer_Pop(RingBuffer_t *rb, uint8_t *data);

/* 获取有效数据数量 */
uint32_t RingBuffer_Count(const RingBuffer_t *rb);


#endif /* INC_RING_BUFFER_H_ */
