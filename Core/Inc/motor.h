/**
  ******************************************************************************
  * @file    motor.h
  * @brief   电机驱动模块：只负责"给多少占空比、往哪个方向"，
  *          不碰 PID（怎么算），也不碰编码器（怎么读）。
  *
  * 用法：
  *   Motor_t motor_a = { &htim2, TIM_CHANNEL_1, GPIOB, GPIO_PIN_0, GPIO_PIN_1, 4199 };
  *   Motor_Init(&motor_a);
  *   Motor_SetDuty(&motor_a, 1268);   // 正转 30%
  *   Motor_SetDuty(&motor_a, -500);   // 反转（本台架是单向，先留接口）
  ******************************************************************************
  */
#ifndef __MOTOR_H
#define __MOTOR_H

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

typedef struct {
  TIM_HandleTypeDef *htim;   /* PWM 定时器（本项目是 TIM2） */
  uint32_t channel;          /* PWM 通道：A=TIM_CHANNEL_1，B=TIM_CHANNEL_3 */
  GPIO_TypeDef *dir_port;    /* 方向脚所在端口（本项目都是 GPIOB） */
  uint16_t dir_in1;          /* IN1 */
  uint16_t dir_in2;          /* IN2 */
  uint16_t out_max;          /* 占空比上限（TIM2 周期 4199） */
} Motor_t;

/* 方向默认正转、CCR 清 0、启动 PWM（替代原来散在 main 里的四行初始化） */
void Motor_Init(Motor_t *m);

/* 有符号占空比：正=正转，负=反转，内部限幅到 ±out_max */
void Motor_SetDuty(Motor_t *m, int16_t duty);

/* 停机：brake=1 刹车（两 IN 同高），brake=0 自由滑行（两 IN 同低） */
void Motor_Stop(Motor_t *m, uint8_t brake);

int16_t Motor_GetDuty(Motor_t *m);   /* 读当前 CCR */
int8_t  Motor_GetDir(Motor_t *m);    /* 1 正转 / -1 反转 / 0 停 */

#ifdef __cplusplus
}
#endif

#endif /* __MOTOR_H */
