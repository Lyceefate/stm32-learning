#include "power.h"

/* 初始化：状态给 NORMAL，上电第一帧再按 raw 判 */
void Power_Init(Power_t *p)
{
  p->state       = PWR_NORMAL;
  p->raw         = 0;
  p->cut_cnt     = 0;
  p->ok_cnt      = 0;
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

/* 公共12V电源状态机，每50ms调用一次
   NORMAL -- 低电压连续2帧 --> CUT
   CUT    -- 电压恢复连续3帧 --> NORMAL */
void Power_Update(Power_t *p, uint16_t raw)
{
  p->raw = raw;

  switch (p->state)
  {
    case PWR_NORMAL:

      /* 低电压连续达到规定帧数，确认断电 */
      if (raw < PWR_RAW_CUT)
      {
        if (++p->cut_cnt >= PWR_CUT_FRAMES)
        {
          p->state   = PWR_CUT;
          p->cut_cnt = 0;
          p->ok_cnt  = 0;
        }
      }
      else
      {
        p->cut_cnt = 0;
      }
      break;

    case PWR_CUT:

      /* 电压恢复并稳定达到规定帧数 */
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

  }
}
uint8_t Power_TakeRestart(Power_t *p)
{
  uint8_t r = p->restart_req;
  p->restart_req = 0;
  return r;
}


const char *Power_StateName(Power_t *p)
{
  switch (p->state)
  {
    case PWR_NORMAL: return "NORMAL";
    case PWR_CUT:    return "CUT";
    default:         return "UNKNOWN";
  }
}
/* 单轴故障检测初始化 */
void MotorFault_Init(MotorFault_t *f)
{
  f->locked   = 0;
  f->timing   = 0;
  f->start_ms = 0;
}
/* 单轴故障检测，每 50 ms 调用一次 */
void MotorFault_Update(MotorFault_t *f,
                       uint16_t raw,
                       float target,
                       float actual,
                       float pwm)
{
  /* 已经锁定，等待手动复位 */
  if (f->locked)
  {
    return;
  }

  /* 有电、有目标、无有效正向转速、输出较大 */
  if (raw > PWR_RAW_OK &&
      target > 1.0f &&
      actual < 1.0f &&
      pwm > 600.0f)
  {
    uint32_t now = HAL_GetTick();

    /* 第一次发现异常，开始计时 */
    if (!f->timing)
    {
      f->timing   = 1;
      f->start_ms = now;
    }
    /* 异常持续达到 1 秒，锁定故障 */
    else if (now - f->start_ms >= MOTOR_FAULT_MS)
    {
      f->locked   = 1;
      f->timing   = 0;
      f->start_ms = 0;
    }
  }
  else
  {
    /* 异常条件消失，重新计时 */
    f->timing   = 0;
    f->start_ms = 0;
  }
}
/* 手动解除单轴故障锁定 */
void MotorFault_Reset(MotorFault_t *f)
{
  MotorFault_Init(f);
}
