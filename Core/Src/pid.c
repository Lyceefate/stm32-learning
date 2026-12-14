#include "pid.h"
void PID_Init(PID_t *p, const PID_Config_t *cfg)
{
  /* 复制控制参数 */
  p->kp = cfg->kp;
  p->ki = cfg->ki;
  p->kd = cfg->kd;

  /* 复制输出限幅参数 */
  p->out_min = cfg->out_min;
  p->out_max = cfg->out_max;

  /* 复制积分限幅参数 */
  p->integral_max = cfg->integral_max;

  /* 清除控制器历史状态 */
  PID_Reset(p);
}
void PID_Reset(PID_t *p)
{
	p->integral = 0.0f;
	p->last_error = 0.0f;
}

float PID_GetIntegral(const PID_t *p)
{
	return p->integral;
}

void PID_ClearIntegral(PID_t *p)
{
	p->integral = 0.0f;
}
void PID_Preload(PID_t *p,
				 float target,
                 float actual,
	             float desired_out)
{


  /* 1. 计算当前误差 */

    float err  = target - actual;

  /* 2. 防止Ki为0或负值时执行积分反算 */

    if (p->ki <= 0.0f)
    {
      p->integral = 0.0f;
      p->last_error = err;
      return;
    }

  /* 3. 根据期望输出反算积分 */

    float I    = (desired_out - p->kp * err) / p->ki;

  /* 4. 将预置积分限制在0到integral_max之间 */

    if (I < 0.0f)
    {
      I = 0.0f;
    }

    if (I > p->integral_max)
    {
      I = p->integral_max;
    }

  /* 5. 保存积分和历史误差 */

    p->integral  = I;
    p->last_error = err;

}
float PID_Calc(PID_t *p, float target, float actual)
{
  /* 零目标停机：清除PI历史状态，禁止残余PWM输出 */
  if (target == 0.0f)
  {
    PID_Reset(p);
    return 0.0f;
  }

  float error = target - actual;

  // 先算“如果这次积分”会到多少，但不马上提交
  float integral_next = p->integral + error;
  if (integral_next >  p->integral_max) integral_next =  p->integral_max;
  if (integral_next < -p->integral_max) integral_next = -p->integral_max;

  float out = p->kp * error
            + p->ki * integral_next
            + p->kd * (error - p->last_error);
  p->last_error = error;

  if (out > p->out_max) { out = p->out_max; }                 // 饱和：这次积分不提交
  else if (out < p->out_min) { out = p->out_min; }            // 饱和：这次积分不提交
  else { p->integral = integral_next; }                       // 没饱和才把积分存进去

  return out;
}


