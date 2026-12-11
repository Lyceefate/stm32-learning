/**
  ******************************************************************************
  * @file    motor.c
  * @brief   TB6612 电机驱动封装：PWM 占空比 + 方向脚 + 停机方式
  ******************************************************************************
  */
#include "motor.h"

/* 内部：设置方向。dir>0 正转，dir<0 反转，0 滑行 */
static void motor_set_dir(Motor_t *m, int8_t dir)
{
  if (dir > 0)
  {
    HAL_GPIO_WritePin(m->dir_port, m->dir_in1, GPIO_PIN_SET);
    HAL_GPIO_WritePin(m->dir_port, m->dir_in2, GPIO_PIN_RESET);
  }
  else if (dir < 0)
  {
    HAL_GPIO_WritePin(m->dir_port, m->dir_in1, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(m->dir_port, m->dir_in2, GPIO_PIN_SET);
  }
  else
  {
    HAL_GPIO_WritePin(m->dir_port, (uint16_t)(m->dir_in1 | m->dir_in2), GPIO_PIN_RESET);
  }
}

void Motor_Init(Motor_t *m)
{
  motor_set_dir(m, 1);                                          /* 先定方向，避免上电乱转 */
  __HAL_TIM_SET_COMPARE(m->htim, m->channel, 0);                /* CCR 先清 0 再使能 */
  HAL_TIM_PWM_Start(m->htim, m->channel);
}

void Motor_SetDuty(Motor_t *m, int16_t duty)
{
  int16_t lim = (int16_t)m->out_max;

  if (duty >  lim) duty =  lim;
  if (duty < -lim) duty = -lim;

  if (duty > 0)      motor_set_dir(m,  1);
  else if (duty < 0) motor_set_dir(m, -1);
  /* duty == 0 时不切方向：保持当前方向、只把占空比归零，避免每帧来回切 */

  uint16_t d = (uint16_t)((duty >= 0) ? duty : -duty);
  __HAL_TIM_SET_COMPARE(m->htim, m->channel, d);
}

void Motor_Stop(Motor_t *m, uint8_t brake)
{
  __HAL_TIM_SET_COMPARE(m->htim, m->channel, 0);

  if (brake)
  {
    HAL_GPIO_WritePin(m->dir_port, m->dir_in1, GPIO_PIN_SET);   /* 两 IN 同高 = 刹车 */
    HAL_GPIO_WritePin(m->dir_port, m->dir_in2, GPIO_PIN_SET);
  }
  else
  {
    HAL_GPIO_WritePin(m->dir_port, (uint16_t)(m->dir_in1 | m->dir_in2), GPIO_PIN_RESET); /* 滑行 */
  }
}

int16_t Motor_GetDuty(Motor_t *m)
{
  return (int16_t)__HAL_TIM_GET_COMPARE(m->htim, m->channel);
}

int8_t Motor_GetDir(Motor_t *m)
{
  GPIO_PinState in1 = HAL_GPIO_ReadPin(m->dir_port, m->dir_in1);
  GPIO_PinState in2 = HAL_GPIO_ReadPin(m->dir_port, m->dir_in2);

  if (in1 == GPIO_PIN_SET   && in2 == GPIO_PIN_RESET) return  1;
  if (in1 == GPIO_PIN_RESET && in2 == GPIO_PIN_SET)   return -1;
  return 0;
}
