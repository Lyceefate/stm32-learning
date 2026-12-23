#ifndef __POWER_H
#define __POWER_H

#include <stdint.h>
#include "stm32f4xx_hal.h"

/* 12V 检测：100k 上臂 + 22k 下臂分压，节点 A 接 PC2 = ADC1_IN12
   分压比 = 12 / (12 * 22/122) = 5.545
   实测（2026-12-12）：12V 开 raw = 2610~2640，关断后母线电容经 122k 慢放
   所以阈值按「额定百分比」取，不用归零判据 */
#define PWR_RAW_NOMINAL   2625u   /* 12V 时 raw 中值 */
#define PWR_RAW_CUT       500u    /* < 额定 20%：判定断电 */
#define PWR_RAW_OK        2400u   /* > 额定 90%：判定有电 */
#define PWR_CUT_FRAMES    2u      /* 连续 2 帧（100 ms）确认断电 */
#define PWR_OK_FRAMES     3u      /* 连续 3 帧（150 ms）确认恢复 */
#define MOTOR_FAULT_MS  1000u  /* 单轴故障确认时间，ms */

typedef enum {
  PWR_NORMAL = 0,   /* 供电正常 */
  PWR_CUT           /* 供电尚未确认正常或已确认断电，禁止电机输出 */
} PowerState_t;

typedef struct {
  PowerState_t state;
  uint16_t raw;         /* 最近一次 12V raw */
  uint8_t  cut_cnt;     /* 连续低电帧计数 */
  uint8_t  ok_cnt;      /* 连续有电帧计数 */
  uint8_t  restart_req; /* 1 = 刚从 CUT 回来，需要走软启动 */
} Power_t;
/* 单轴电机故障检测 */
typedef struct {
  uint8_t  locked;      /* 0=正常，1=故障锁定 */
  uint8_t  timing;      /* 0=未计时，1=正在计时 */
  uint32_t start_ms;    /* 异常出现的起始时间 */
} MotorFault_t;
void        Power_Init(Power_t *p);
void        Power_ReadAdc(ADC_HandleTypeDef *h, uint16_t *raw12, uint16_t *rawtemp);
void Power_Update(Power_t *p, uint16_t raw);
uint8_t     Power_TakeRestart(Power_t *p);      /* 取走 restart 标志，取过即清 0 */
const char *Power_StateName(Power_t *p);
/* 单轴电机故障检测接口 */
void MotorFault_Init(MotorFault_t *f);

void MotorFault_Update(MotorFault_t *f,
                       uint16_t raw,
                       float target,
                       float actual,
                       float pwm);

void MotorFault_Reset(MotorFault_t *f);
#endif
