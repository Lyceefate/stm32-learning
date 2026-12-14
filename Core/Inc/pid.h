#ifndef PID_H
#define PID_H

/* PID配置参数 */
typedef struct
{
  float kp;
  float ki;
  float kd;

  float out_min;
  float out_max;

  float integral_max;

} PID_Config_t;
/* PID控制器 */
typedef struct
{
  float kp;
  float ki;
  float kd;

  float integral;       /* 误差累计值 */
  float last_error;     /* 上一次误差 */

  float out_min;        /* 输出下限 */
  float out_max;        /* 输出上限 */

  float integral_max;   /* 积分累计值上限 */

} PID_t;

/* 初始化控制器参数并清除历史状态 */
void PID_Init(PID_t *p, const PID_Config_t *cfg);
/* 清除控制器历史状态，保留控制参数 */
void PID_Reset(PID_t *p);
/*通过PID模块的公共接口读取积分*/
float PID_GetIntegral(const PID_t *p);
/*单独清理积分*/
void PID_ClearIntegral(PID_t *p);
/* 根据期望输出反算积分，用于控制权交接 */
void PID_Preload(PID_t *p,
                 float target,
                 float actual,
                 float desired_out);
/* 执行一次PID计算，返回控制输出 */
float PID_Calc(PID_t *p, float target, float actual);

#endif /* PID_H */
