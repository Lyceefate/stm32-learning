#include "power.h"

/* 初始化：状态给 NORMAL，上电第一帧再按 raw 判 */
void Power_Init(Power_t *p)
{
  p->state       = PWR_NORMAL;
  p->raw         = 0;
  p->cut_cnt     = 0;
  p->ok_cnt      = 0;
  p->fault_ms    = 0;
  p->restart_req = 0;
}

/* 读两路：rank1 = 12V（PC2/IN12），rank2 = 温度
   注意 EOCSelection 用 SINGLE_CONV，每转完一个通道 EOC 就置位，
   所以两次 Poll 依次拿到 rank1、rank2 */
void Power_ReadAdc(ADC_HandleTypeDef *h, uint16_t *raw12, uint16_t *rawtemp)
{
  *raw12   = 0;
  *rawtemp = 0;

  HAL_ADC_Start(h);
  if (HAL_ADC_PollForConversion(h, 10) == HAL_OK) *raw12   = HAL_ADC_GetValue(h);
  if (HAL_ADC_PollForConversion(h, 10) == HAL_OK) *rawtemp = HAL_ADC_GetValue(h);
  HAL_ADC_Stop(h);
}

/* 状态机：每 50 ms 调一次
   NORMAL  --raw<500 连续 2 帧-->  CUT        （停机 + 冻积分）
   CUT     --raw>2400 连续 3 帧--> NORMAL     （置 restart_req，走软启动）
   NORMAL  --有电/actual≈0/pwm>600 持续 1s--> FAULT（刹车锁死，等 reset） */
void Power_Update(Power_t *p, uint16_t raw, float target, float actual, float pwm)
{
  p->raw = raw;

  switch (p->state)
  {
  case PWR_NORMAL:
    /* 断电判据：带迟滞，低于 20% 额定才认 */
    if (raw < PWR_RAW_CUT)
    {
      if (++p->cut_cnt >= PWR_CUT_FRAMES)
      {
        p->state    = PWR_CUT;
        p->cut_cnt  = 0;
        p->ok_cnt   = 0;
        p->fault_ms = 0;
      }
    }
    else
    {
      p->cut_cnt = 0;
    }

    /* 故障判据：有电、有目标、但转速≈0 且输出已经很大 */
    if (raw > PWR_RAW_OK && target > 1.0f && actual < 1.0f && pwm > 600.0f)
    {
      if (p->fault_ms == 0) p->fault_ms = HAL_GetTick();
      else if (HAL_GetTick() - p->fault_ms >= PWR_FAULT_MS)
      {
        p->state    = PWR_FAULT;
        p->fault_ms = 0;
      }
    }
    else
    {
      p->fault_ms = 0;
    }
    break;

  case PWR_CUT:
    /* 恢复判据：回到 90% 额定并稳定 3 帧 */
    if (raw > PWR_RAW_OK)
    {
      if (++p->ok_cnt >= PWR_OK_FRAMES)
      {
        p->state       = PWR_NORMAL;
        p->ok_cnt      = 0;
        p->cut_cnt     = 0;
        p->restart_req = 1;
      }
    }
    else
    {
      p->ok_cnt = 0;
    }
    break;

  case PWR_FAULT:
    /* 锁死：断电/来电都不自动恢复，等 reset 命令 */
    break;
  }
}

/* 取走一次「刚恢复供电」事件，主循环据此启动软启动 */
uint8_t Power_TakeRestart(Power_t *p)
{
  uint8_t r = p->restart_req;
  p->restart_req = 0;
  return r;
}

/* reset 命令：解锁 FAULT，并让下一帧走软启动，避免解锁就冲 */
void Power_Reset(Power_t *p)
{
  p->state       = PWR_NORMAL;
  p->cut_cnt     = 0;
  p->ok_cnt      = 0;
  p->fault_ms    = 0;
  p->restart_req = 1;
}

const char *Power_StateName(Power_t *p)
{
  switch (p->state)
  {
  case PWR_CUT:   return "CUT";
  case PWR_FAULT: return "FAULT";
  default:        return "NORMAL";
  }
}
