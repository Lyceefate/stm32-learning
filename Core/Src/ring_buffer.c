#include "ring_buffer.h"

/* 初始化环形缓冲区 */
void RingBuffer_Init(RingBuffer_t *rb)
{
    atomic_init(&rb->head, 0U);
    atomic_init(&rb->tail, 0U);
}

/* 判断缓冲区是否为空 */
int RingBuffer_IsEmpty(const RingBuffer_t *rb)
{
    unsigned int head = atomic_load(&rb->head);
    unsigned int tail = atomic_load(&rb->tail);

    return (head == tail);
}

/* 判断缓冲区是否已满 */
int RingBuffer_IsFull(const RingBuffer_t *rb)
{
    unsigned int head = atomic_load(&rb->head);
    unsigned int tail = atomic_load(&rb->tail);

    /* 计算下一次写入后的索引 */
    unsigned int next = (head + 1U) % RING_BUFFER_SIZE;

    return (next == tail);
}

/* 写入一个字节，成功返回1，缓冲区已满返回0 */
int RingBuffer_Push(RingBuffer_t *rb, uint8_t data)
{
    /* 1. 读取当前读写索引 */
    unsigned int head = atomic_load(&rb->head);
    unsigned int tail = atomic_load(&rb->tail);

    /* 2. 计算下一个写入索引 */
    unsigned int next = (head + 1U) % RING_BUFFER_SIZE;

    /* 3. 判断缓冲区是否已满 */
    if (next == tail)
    {
        return 0;
    }

    /* 4. 将数据写入当前head对应的位置 */
    rb->buffer[head] = data;

    /* 5. 更新写入索引 */
    atomic_store(&rb->head, next);

    return 1;
}

/* 读取一个字节，成功返回1，空时返回0 */
int RingBuffer_Pop(RingBuffer_t *rb, uint8_t *data)
{
    /* 1. 读取当前读写索引 */
    unsigned int head = atomic_load(&rb->head);
    unsigned int tail = atomic_load(&rb->tail);

    /* 2. 判断缓冲区是否为空 */
    if (head == tail)
    {
        return 0;
    }

    /* 3. 将 tail 指向的数据通过 data 指针传给外部 */
    *data = rb->buffer[tail];

    /* 4. 计算下一个读取索引，处理回绕 */
    unsigned int next = (tail + 1U) % RING_BUFFER_SIZE;

    /* 5. 更新读取索引 */
    atomic_store(&rb->tail, next);

    return 1;
}

/* 获取有效数据数量 */
uint32_t RingBuffer_Count(const RingBuffer_t *rb)
{
    /* 1. 读取当前读写索引 */
    unsigned int head = atomic_load(&rb->head);
    unsigned int tail = atomic_load(&rb->tail);

    unsigned int result = (head + RING_BUFFER_SIZE - tail) % RING_BUFFER_SIZE;

    /* 3. 返回有效数据数量 */
    return result;
}
