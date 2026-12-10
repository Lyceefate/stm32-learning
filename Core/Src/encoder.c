/* encoder.c —— 编码器模块（P3 第 1 步）
 * 等价于原 main.c 的写法：delta / 1300 计数每圈 × (1/dt) × 60 = RPM。
 * 采样周期用标称 0.05 s（和原代码一致，不测实际 jitter）。
 */
#include "encoder.h"

#define ENCODER_CPR  1300.0f   /* 每圈计数，口径见 docs/tests/标定口径.md */

void Encoder_Init(Encoder_t *enc, TIM_HandleTypeDef *htim)
{
  enc->htim     = htim;
  enc->last_cnt = (int16_t)htim->Instance->CNT;
  enc->delta    = 0;
  enc->rpm      = 0.0f;
}

void Encoder_Update(Encoder_t *enc, float dt_s)
{
  int16_t now_cnt = (int16_t)enc->htim->Instance->CNT;   /* 16 位，读出来就是 0..65535 */
  enc->delta      = (int16_t)(now_cnt - enc->last_cnt);  /* 强转回 int16 自动处理回绕 */
  enc->last_cnt   = now_cnt;
  enc->rpm        = (float)enc->delta / ENCODER_CPR / dt_s * 60.0f;
}

float Encoder_GetRpm(const Encoder_t *enc)
{
  return enc->rpm;
}
