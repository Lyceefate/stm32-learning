/* encoder.h —— 编码器模块（P3 第 1 步）
 * 只干一件事：每 50 ms 读一次 CNT，差分算出转速（RPM）。
 * P3 计划：encoder → motor → pid → cmd，每拆一块都上板回归一次。
 */
#ifndef __ENCODER_H
#define __ENCODER_H

#include "main.h"

typedef struct {
  TIM_HandleTypeDef *htim;   /* A 电机 = &htim4，B 电机 = &htim8 */
  int16_t last_cnt;          /* 上次读到的 CNT（16 位，靠强制转换处理回绕） */
  int16_t delta;             /* 最近一次的计数差，带方向 */
  float   rpm;               /* 最近一次算出的转速 */
} Encoder_t;

void  Encoder_Init(Encoder_t *enc, TIM_HandleTypeDef *htim);
void  Encoder_Update(Encoder_t *enc, float dt_s);
float Encoder_GetRpm(const Encoder_t *enc);

#endif /* __ENCODER_H */
