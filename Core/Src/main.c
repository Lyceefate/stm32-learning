/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include <stdio.h>
#include "encoder.h"
#include "motor.h"
#include "power.h"
#include "pid.h"
#include "cmd.h"
#include "ring_buffer.h"
#include <string.h>
#include "uart_tx.h"
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
typedef struct {
  uint8_t  active;  // 1 = 恢复软启动中
  uint8_t  ok_cnt;  // 连续几帧到 70% 目标
} SoftStart_t;
/* 控制周期统计 */
typedef struct
{
    uint32_t count;       /* 统计样本数量 */
    uint32_t min_dt;      /* 最短控制周期，单位ms */
    uint32_t max_dt;      /* 最长控制周期，单位ms */
    uint64_t sum_dt;      /* 控制周期累计时间，单位ms */
    uint32_t over_50;     /* 超过50ms的次数 */
    uint32_t over_55;     /* 超过55ms的次数 */
    uint32_t over_60;     /* 超过60ms的次数 */

} ControlStats_t;
/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define RPM_TO_PWM     12.7f   /* 空载标定：1 RPM 约 12.7 个 pwm（65→840、100→1268） */
#define RESTART_RATIO  0.7f    /* 软启动把转速带到目标的 70% 再交回 PID */
#define FAULT_TEST_ENABLE  0
#define REBOOT_TIMEOUT_MS 500U /* 异步重启最大等待时间 */
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/
ADC_HandleTypeDef hadc1;

TIM_HandleTypeDef htim2;
TIM_HandleTypeDef htim4;
TIM_HandleTypeDef htim8;

UART_HandleTypeDef huart1;
DMA_HandleTypeDef hdma_usart1_tx;

/* USER CODE BEGIN PV */
float target_rpm = 65.0f;   // 目标转速
float actual_rpm = 0.0f;    // 实际转速
float target_rpm_b = 65.0f;
float actual_rpm_b = 0.0f;
Encoder_t enc_a;   /* A 电机 = TIM4 */
Encoder_t enc_b;   /* B 电机 = TIM8 */
static RingBuffer_t rx_ring;    //  串口接收环形缓冲区
static ControlStats_t control_stats = {0};
/* 串口接收状态 */
typedef enum
{
    RX_NORMAL = 0,   /* 正常接收 */
    RX_OVERFLOW,     /* 缓冲区溢出，等待主循环处理 */
    RX_RECOVER       /* 积压数据处理完毕，等待恢复接收 */
} RxState_t;

static atomic_uint rx_state = RX_NORMAL;
uint8_t rx_byte = 0;         // 中断里收的单字节
/* 双轴共用PID配置 */
static const PID_Config_t pid_config = {
  .kp = 20.0f,
  .ki = 0.45f,
  .kd = 0.0f,

  .out_min = 0.0f,
  .out_max = 4199.0f,

  .integral_max = 12000.0f
};

/* 两轴独立控制器实例 */
PID_t pid_a;
PID_t pid_b;
SoftStart_t ss_a = {0};
SoftStart_t ss_b = {0};
Motor_t motor_a = { &htim2, TIM_CHANNEL_1, GPIOB, GPIO_PIN_0, GPIO_PIN_1, 4199 };
Motor_t motor_b = { &htim2, TIM_CHANNEL_3, GPIOB, BIN1_Pin, BIN2_Pin, 4199 };
Power_t pwr;              /* 公共12V电源状态机 */

MotorFault_t fault_a;     /* A轴故障状态 */
MotorFault_t fault_b;     /* B轴故障状态 */
#if FAULT_TEST_ENABLE
static uint8_t test_fault_a = 0;
static uint8_t test_fault_b = 0;
#endif

uint16_t raw12_now = 0;
uint16_t rawtemp_now = 0;

/* 异步重启等待标志 */
static uint8_t reboot_pending = 0U;

/* 异步重启等待起始时间 */
static uint32_t reboot_start_ms = 0U;

/* 因发送队列空间不足而主动丢弃的遥测帧数 */
static uint32_t telemetry_drop_count = 0U;
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_DMA_Init(void);
static void MX_USART1_UART_Init(void);
static void MX_TIM2_Init(void);
static void MX_TIM4_Init(void);
static void MX_TIM8_Init(void);
static void MX_ADC1_Init(void);
/* USER CODE BEGIN PFP */
static void ControlStats_Reset(ControlStats_t *stats);
static void ControlStats_Print(const ControlStats_t *stats);
/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */
int __io_putchar(int ch)
{
  HAL_UART_Transmit(&huart1, (uint8_t *)&ch, 1, HAL_MAX_DELAY);  // 把 1 个字节丢给串口
  return ch;
}



/* 恢复软启动：固定输出，达到交接条件后预置PI积分 */
static float SoftStart_Update(SoftStart_t *ss,
                              PID_t *p,
                              float target,
                              float actual)
{
    if (target < 1.0f)                       /* 目标为 0：直接停 */
    {
        ss->active = 0;
        ss->ok_cnt = 0;
        PID_Reset(p);
        return 0.0f;
    }

    if (actual >= RESTART_RATIO * target) ss->ok_cnt++;
    else                                  ss->ok_cnt = 0;

    if (ss->ok_cnt >= 3)
    {
      float want = RPM_TO_PWM * target;

      /* 预置PID内部状态，准备下一帧接管 */
      PID_Preload(p, target, actual, want);

      ss->active = 0;
      ss->ok_cnt = 0;

      /* 交接帧继续保持软启动输出 */
      return want;
    }

    PID_ClearIntegral(p);                     /* 软启动期间积分不进也不涨 */
    return RPM_TO_PWM * target;


}
/* 单轴复位：停机、清目标、清控制器状态、解除故障 */
static void Axis_Reset(Motor_t *motor,
                       MotorFault_t *fault,
                       PID_t *pid,
                       SoftStart_t *ss,
                       float *target)
{
  /* 立即停止该轴输出 */
  Motor_Stop(motor, 0);

  /* 目标转速归零 */
  *target = 0.0f;

  /* 清除PI历史状态 */
  PID_Reset(pid);

  /* 清除软启动状态 */
  ss->active = 0;
  ss->ok_cnt = 0;

  /* 解除故障锁定 */
  MotorFault_Reset(fault);
#if FAULT_TEST_ENABLE
if (fault == &fault_a)
{
  test_fault_a = 0;
}
else if (fault == &fault_b)
{
  test_fault_b = 0;
}
#endif
}
/* 处理单轴调速命令 */
static void HandleSpeedCommand(const CMD_Result_t *cmd,
                               float *target,
                               uint8_t locked,
                               const char *name,
                               const char *reset_cmd,
                               char axis)
{
    /* 1. 判断当前轴是否故障锁定 */
    if (locked)
    {
        UART_TX_Printf("ERR %c fault, send %s\r\n", axis, reset_cmd);
        return;
    }

    /* 2. 根据命令解析状态执行对应操作 */
    switch (cmd->status)
    {
        case CMD_OK:
        {
            /* 保存实际目标转速 */
            *target = cmd->value;

            /* 将目标转速扩大10倍并四舍五入 */
            int speed10 = (int)(cmd->value * 10.0f + 0.5f);

            /* 保留一位小数回复串口 */
            UART_TX_Printf("OK %s=%d.%d\r\n", name, speed10 / 10, speed10 % 10);

            break;
        }

        case CMD_INVALID_FORMAT:
            UART_TX_Printf("ERR %s invalid format\r\n", name);
            break;

        case CMD_OUT_OF_RANGE:
            UART_TX_Printf("ERR %s 0 or 1~200\r\n", name);
            break;

        default:
            UART_TX_Printf("ERR %s unknown status\r\n", name);
            break;
    }
}
/* 解析并执行一条完整的串口命令 */
static void CMD_Execute(const char *line)
{
    CMD_Result_t cmd = CMD_Parse(line);

    switch (cmd.type)
    {
    /* A轴调速 */
    case CMD_SPEED_A:
        HandleSpeedCommand(&cmd,
                           &target_rpm,
                           fault_a.locked,
                           "speed",
                           "reseta",
                           'A');
        break;
    /* B轴调速 */
    case CMD_SPEED_B:
        HandleSpeedCommand(&cmd,
                           &target_rpm_b,
                           fault_b.locked,
                           "speedb",
                           "resetb",
                           'B');
        break;
    /* 点亮LED */
    case CMD_LED_ON:
        HAL_GPIO_WritePin(LED0_GPIO_Port, LED0_Pin, GPIO_PIN_RESET);
        UART_TX_Printf("LED ON\r\n");
        break;
    /* 熄灭LED */
    case CMD_LED_OFF:
        HAL_GPIO_WritePin(LED0_GPIO_Port, LED0_Pin, GPIO_PIN_SET);
        UART_TX_Printf("LED OFF\r\n");
        break;
    /* 帮助信息 */
    case CMD_HELP:
        UART_TX_Printf("cmds: speed <0 or 1-200> | speedb <0 or 1-200> | "
                "reseta | resetb | reset | reboot | "
                "led on | led off | stat | stat reset | help\r\n" );
        break;
    /* A轴复位 */
    case CMD_RESET_A:
        Axis_Reset(&motor_a,
                   &fault_a,
                   &pid_a,
                   &ss_a,
                   &target_rpm);

        UART_TX_Printf("OK reseta\r\n");
        break;
    /* B轴复位 */
    case CMD_RESET_B:
        Axis_Reset(&motor_b,
                   &fault_b,
                   &pid_b,
                   &ss_b,
                   &target_rpm_b);

        UART_TX_Printf("OK resetb\r\n");
        break;
    /* 全局复位 */
    case CMD_RESET:
        Axis_Reset(&motor_a,
                   &fault_a,
                   &pid_a,
                   &ss_a,
                   &target_rpm);

        Axis_Reset(&motor_b,
                   &fault_b,
                   &pid_b,
                   &ss_b,
                   &target_rpm_b);

        UART_TX_Printf("OK reset\r\n");
        break;
    /* MCU重启 */
    case CMD_REBOOT:
        UART_TX_Printf("reboot\r\n");
        reboot_start_ms = HAL_GetTick();
        reboot_pending = 1U;
        break;
    /*  查看控制周期统计结果 */
    case CMD_STAT:
        ControlStats_Print(&control_stats);
        break;
    /* 清空控制周期统计结果 */
    case CMD_STAT_RESET:
        ControlStats_Reset(&control_stats);
        UART_TX_Printf("OK stat reset\r\n");
        break;
    /* 查询串口发送统计 */
    case CMD_TXSTAT:
    {
        UART_TX_Stats_t stats = UART_TX_GetStats();
        UART_TX_Printf("TXSTAT ok=%lu full=%lu format=%lu drop=%lu\r\n",
                (unsigned long)stats.enqueue_ok,
                (unsigned long)stats.queue_full,
                (unsigned long)stats.format_error,
                (unsigned long)telemetry_drop_count);
        break;
    }
    /* 清空串口发送统计 */
    case CMD_TXSTAT_RESET:
        UART_TX_ResetStats();
        telemetry_drop_count = 0U;
        UART_TX_Printf("OK txstat reset\r\n");
        break;
#if FAULT_TEST_ENABLE
    /* A轴故障注入 */
    case CMD_TEST_A:
        if (!fault_a.locked &&
            pwr.state == PWR_NORMAL &&
            target_rpm > 1.0f &&
            actual_rpm > 1.0f &&
            Motor_GetDuty(&motor_a) > 600)
        {
            test_fault_a = 1;
            UART_TX_Printf("OK test fault A\r\n");
        }
        else
        {
            UART_TX_Printf("ERR test condition\r\n");
        }
        break;
    /* B轴故障注入 */
    case CMD_TEST_B:
        if (!fault_b.locked &&
            pwr.state == PWR_NORMAL &&
            target_rpm_b > 1.0f &&
            actual_rpm_b > 1.0f &&
            Motor_GetDuty(&motor_b) > 600)
        {
            test_fault_b = 1;
            UART_TX_Printf("OK test fault B\r\n");
        }
        else
        {
            UART_TX_Printf("ERR test condition\r\n");
        }
        break;
#endif

    default:
        UART_TX_Printf("ERR: %s\r\n", line);
        break;
    }
}
/* 从环形缓冲区读取数据并组装串口命令 */
static void UART_ProcessRx(void)
{
    static char rx_buf[32];
    static uint8_t rx_len = 0U;
    static uint8_t line_overflow = 0U;  /* 当前命令超长标志 */

    uint8_t data;

    /* 每轮主循环最多处理16个字节 */
    for (uint32_t i = 0; i < 16U; i++)
    {
        /* 1. 尝试读取一个字节，缓冲区为空则退出循环 */
        if (!RingBuffer_Pop(&rx_ring, &data))
        {
            break;
        }
        /* 2. 判断是否收到换行符 */
        if (data == '\r' || data == '\n')
        {
            /* 遇到空行时继续读取 */
            if (rx_len == 0U)
            {
                continue;
            }
            /* 超长命令 */
            else if (line_overflow)
            {
                UART_TX_Printf("ERR line too long\r\n");
            }
            /* 命令中存在非法零字节 */
            else if (memchr(rx_buf, '\0', rx_len) != NULL)
            {
                UART_TX_Printf("ERR invalid byte\r\n");
            }
            /* 正常命令 */
            else
            {
                rx_buf[rx_len] = '\0';
                CMD_Execute(rx_buf);
            }

            rx_len = 0U;
            line_overflow = 0U;

            break;
        }
        /* 4. 普通字符则追加到命令缓冲区 */
        else if (rx_len < sizeof(rx_buf) - 1U)
        {
            rx_buf[rx_len] = data;
            rx_len++;
        }
        else
        {
            line_overflow = 1U;
        }
    }
    unsigned int state = atomic_load(&rx_state);
    if (state == RX_OVERFLOW && RingBuffer_IsEmpty(&rx_ring))
    {
        rx_len = 0U;
        line_overflow = 0U;
        atomic_store(&rx_state, RX_RECOVER);
        UART_TX_Printf("ERR rx overflow\r\n");
    }
}
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
    static uint8_t last_is_newline = 0U;

    if (huart->Instance == USART1)
    {
        unsigned int state = atomic_load(&rx_state);

        switch (state)
        {
        case RX_NORMAL:
            /* 正常写入，失败时记录字符类型并进入溢出状态 */
            if (!RingBuffer_Push(&rx_ring, rx_byte))
            {
                last_is_newline = (rx_byte == '\r' || rx_byte == '\n');
                atomic_store(&rx_state, RX_OVERFLOW);
            }
            break;

        case RX_OVERFLOW:
            /* 丢弃当前字符，更新最后一个字符的类型 */
            last_is_newline = (rx_byte == '\r' || rx_byte == '\n');
            break;

        case RX_RECOVER:
            /* 根据上一个字符和当前字符决定是否恢复接收 */
            if (last_is_newline)
            {
                RingBuffer_Push(&rx_ring, rx_byte);
                atomic_store(&rx_state, RX_NORMAL);
            }
            else if (rx_byte == '\r' || rx_byte == '\n')
            {
                atomic_store(&rx_state, RX_NORMAL);
            }
            break;

        default:
            break;
        }

        HAL_UART_Receive_IT(&huart1, &rx_byte, 1);
    }
}
/* 更新控制周期统计数据 */
static void ControlStats_Update(ControlStats_t *stats, uint32_t dt_ms)
{
    /* 如果是第一个样本，或者当前周期小于历史最小值，更新 min_dt */
    if (stats->count == 0U || dt_ms < stats->min_dt)
    {
        stats->min_dt = dt_ms;
    }
    /* 如果当前周期大于历史最大值，更新 max_dt */
    if (dt_ms > stats->max_dt)
    {
        stats->max_dt = dt_ms;
    }
    /* 分别判断是否超过50、55、60ms，更新对应计数 */
    if (dt_ms > 50)
    {
        stats->over_50++;
    }
    if (dt_ms > 55)
    {
        stats->over_55++;
    }
    if (dt_ms > 60)
    {
        stats->over_60++;
    }
    /* 将当前周期累加到 sum_dt */
    stats->sum_dt += dt_ms;
    /* 更新计数 */
    stats->count ++;
}
/* 清空控制周期统计数据 */
static void ControlStats_Reset(ControlStats_t *stats)
{
    *stats = (ControlStats_t){0};
}
/* 输出控制周期统计结果 */
static void ControlStats_Print(const ControlStats_t *stats)
{
    if (stats->count == 0U)
    {
        UART_TX_Printf("ERR no samples\r\n");
        return;
    }
    float avg_dt = (float)stats->sum_dt / stats->count;
    uint32_t avg100 = (uint32_t)(avg_dt * 100.0f + 0.5f);
    UART_TX_Printf("STAT count=%lu min=%lu max=%lu avg=%lu.%02lu over50=%lu over55=%lu over60=%lu\r\n",
            (unsigned long)stats->count,
            (unsigned long)stats->min_dt,
            (unsigned long)stats->max_dt,
            (unsigned long)(avg100 / 100U),
            (unsigned long)(avg100 % 100U),
            (unsigned long)stats->over_50,
            (unsigned long)stats->over_55,
            (unsigned long)stats->over_60);
}
/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_DMA_Init();
  MX_USART1_UART_Init();
  MX_TIM2_Init();
  MX_TIM4_Init();
  MX_TIM8_Init();
  MX_ADC1_Init();
  /* USER CODE BEGIN 2 */
  /* 方向默认正转、CCR 清 0、启动 PWM（原来散在这儿的四行都收进 motor 模块） */
  Motor_Init(&motor_a);
  Motor_Init(&motor_b);
  HAL_TIM_Encoder_Start(&htim4, TIM_CHANNEL_ALL);
  HAL_TIM_Encoder_Start(&htim8, TIM_CHANNEL_ALL);
  Encoder_Init(&enc_a, &htim4);
  Encoder_Init(&enc_b, &htim8);
  Power_Init(&pwr);

  MotorFault_Init(&fault_a);
  MotorFault_Init(&fault_b);

  PID_Init(&pid_a, &pid_config);
  PID_Init(&pid_b, &pid_config);

  uint32_t last_time = HAL_GetTick();

  /* 初始化串口接收环形缓冲区 */
  RingBuffer_Init(&rx_ring);

  /* 启动串口单字节中断接收 */
  HAL_UART_Receive_IT(&huart1, &rx_byte, 1);

  /* 初始化串口发送队列 */
  UART_TX_Init();

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {

      uint32_t now = HAL_GetTick();

      if (now - last_time >= 50U)
      {
          uint32_t dt_ms = now - last_time;
          last_time = now;

          ControlStats_Update(&control_stats, dt_ms);

          Encoder_Update(&enc_a, 0.05f);
          Encoder_Update(&enc_b, 0.05f);
	      actual_rpm   = Encoder_GetRpm(&enc_a);
	      actual_rpm_b = Encoder_GetRpm(&enc_b);

	      uint32_t pwm_a_now = __HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_1);
	      uint32_t pwm_b_now = __HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_3);
	      Power_ReadAdc(&hadc1, &raw12_now, &rawtemp_now);
	      /* 1. 更新公共电源状态 */
	      Power_Update(&pwr, raw12_now);

	      /* 2. 分别检测A、B轴故障 */
	      float fault_rpm_a = actual_rpm;

	      #if FAULT_TEST_ENABLE
	      if (test_fault_a)
	      {
	        fault_rpm_a = 0.0f;
	      }
	      #endif

	      MotorFault_Update(&fault_a,
	                        raw12_now,
	                        target_rpm,
	                        fault_rpm_a,
	                        (float)pwm_a_now);

#if FAULT_TEST_ENABLE
if (fault_a.locked ||
    pwr.state == PWR_CUT ||
    !fault_a.timing)
{
  test_fault_a = 0;
}
#endif
          float fault_rpm_b = actual_rpm_b;

          #if FAULT_TEST_ENABLE
          if (test_fault_b)
          {
            fault_rpm_b = 0.0f;
          }
          #endif

          MotorFault_Update(&fault_b,
                            raw12_now,
                            target_rpm_b,
                            fault_rpm_b,
                            (float)pwm_b_now);

#if FAULT_TEST_ENABLE
if (fault_b.locked ||
    pwr.state == PWR_CUT ||
    !fault_b.timing)
{
  test_fault_b = 0;
}
#endif

	      /* 3. 公共电源断电，两轴同时停机 */
	      if (pwr.state == PWR_CUT)
	      {
	        Motor_Stop(&motor_a, 0);
	        Motor_Stop(&motor_b, 0);

	        PID_ClearIntegral(&pid_a);
	        PID_ClearIntegral(&pid_b);
	      }
	      else
	      {
	        /* 4. 恢复供电，仅允许无故障轴软启动 */
	        if (Power_TakeRestart(&pwr))
	        {
	          if (!fault_a.locked)
	          {
	            ss_a.active = 1;
	            ss_a.ok_cnt = 0;

	            PID_ClearIntegral(&pid_a);
	          }

	          if (!fault_b.locked)
	          {
	            ss_b.active = 1;
	            ss_b.ok_cnt = 0;

	            PID_ClearIntegral(&pid_b);
	          }
	        }

	        /* 5. A轴独立控制 */
	        if (fault_a.locked)
	        {
	          Motor_Stop(&motor_a, 1);

	          PID_Reset(&pid_a);

	          ss_a.active = 0;
	          ss_a.ok_cnt = 0;
	        }
	        else
	        {
	            float out_a;

	            if (ss_a.active)
	            {
	              out_a = SoftStart_Update(&ss_a,
	                                       &pid_a,
	                                       target_rpm,
	                                       actual_rpm);
	            }
	            else
	            {
	              out_a = PID_Calc(&pid_a,
	                               target_rpm,
	                               actual_rpm);
	            }

	            Motor_SetDuty(&motor_a, (int16_t)out_a);
	        }

	        /* 6. B轴独立控制 */
	        if (fault_b.locked)
	        {
	          Motor_Stop(&motor_b, 1);

	          PID_Reset(&pid_b);

	          ss_b.active = 0;
	          ss_b.ok_cnt = 0;
	        }
	        else
	        {
	            float out_b;

	            if (ss_b.active)
	            {
	              out_b = SoftStart_Update(&ss_b,
	                                       &pid_b,
	                                       target_rpm_b,
	                                       actual_rpm_b);
	            }
	            else
	            {
	              out_b = PID_Calc(&pid_b,
	                               target_rpm_b,
	                               actual_rpm_b);
	            }

	            Motor_SetDuty(&motor_b, (int16_t)out_b);
	        }
	      }
    }

      static uint32_t last_plot = 0;
      if (HAL_GetTick() - last_plot >= 50 && reboot_pending == 0)
      {
          last_plot = HAL_GetTick();
          if (UART_TX_FreeSlots() > UART_TX_CMD_RESERVE)
          {
              /* actual 打一位小数：用整数拼出小数点，不依赖浮点 printf（新库默认不链） */
              int32_t a10 = (int32_t)(actual_rpm * 10.0f + 0.5f);
              int32_t b10 = (int32_t)(actual_rpm_b * 10.0f + 0.5f);
              if (a10 < 0) a10 = 0;
              if (b10 < 0) b10 = 0;
              int32_t target_a10 = (int32_t)(target_rpm * 10.0f + 0.5f);
              int32_t target_b10 = (int32_t)(target_rpm_b * 10.0f + 0.5f);

              /* 12列遥测：双轴控制数据 + 电源状态 + 独立故障 */
              UART_TX_Printf("%d.%d,%d.%d,%d,%d,%d.%d,%d.%d,%d,%d,%d,%d,%d,%d\n",
                            (int)(target_a10 / 10),
                            (int)(target_a10 % 10),
                            (int)(a10 / 10),
                            (int)(a10 % 10),
                            (int)__HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_1),
                            (int)PID_GetIntegral(&pid_a),
                            (int)(target_b10 / 10),
                            (int)(target_b10 % 10),
                            (int)(b10 / 10),
                            (int)(b10 % 10),
                            (int)pwr.state,
                            (int)__HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_3),
                            (int)PID_GetIntegral(&pid_b),
                            (int)fault_a.locked,
                            (int)fault_b.locked,
                            (int)raw12_now);
          }
          else
          {
              telemetry_drop_count++;
          }
      }
      UART_TX_Process();

    if (reboot_pending == 0U)
    {
        if (UART_TX_FreeSlots() >= UART_TX_CMD_RESERVE)
        {
            UART_ProcessRx();
        }
    }
    else
    {
        uint32_t reboot_now_ms = HAL_GetTick();
        uint32_t reboot_dt_ms = reboot_now_ms - reboot_start_ms;

        if (UART_TX_IsIdle() || reboot_dt_ms >= REBOOT_TIMEOUT_MS)
        {
            NVIC_SystemReset();
        }
    }

    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = 8;
  RCC_OscInitStruct.PLL.PLLN = 336;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 4;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV4;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV2;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_5) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief ADC1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_ADC1_Init(void)
{

  /* USER CODE BEGIN ADC1_Init 0 */

  /* USER CODE END ADC1_Init 0 */

  ADC_ChannelConfTypeDef sConfig = {0};

  /* USER CODE BEGIN ADC1_Init 1 */

  /* USER CODE END ADC1_Init 1 */

  /** Configure the global features of the ADC (Clock, Resolution, Data Alignment and number of conversion)
  */
  hadc1.Instance = ADC1;
  hadc1.Init.ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4;
  hadc1.Init.Resolution = ADC_RESOLUTION_12B;
  hadc1.Init.ScanConvMode = ENABLE;
  hadc1.Init.ContinuousConvMode = DISABLE;
  hadc1.Init.DiscontinuousConvMode = DISABLE;
  hadc1.Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE;
  hadc1.Init.ExternalTrigConv = ADC_SOFTWARE_START;
  hadc1.Init.DataAlign = ADC_DATAALIGN_RIGHT;
  hadc1.Init.NbrOfConversion = 2;
  hadc1.Init.DMAContinuousRequests = DISABLE;
  hadc1.Init.EOCSelection = ADC_EOC_SINGLE_CONV;
  if (HAL_ADC_Init(&hadc1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure for the selected ADC regular channel its corresponding rank in the sequencer and its sample time.
  */
  sConfig.Channel = ADC_CHANNEL_12;
  sConfig.Rank = 1;
  sConfig.SamplingTime = ADC_SAMPLETIME_480CYCLES;
  if (HAL_ADC_ConfigChannel(&hadc1, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure for the selected ADC regular channel its corresponding rank in the sequencer and its sample time.
  */
  sConfig.Channel = ADC_CHANNEL_TEMPSENSOR;
  sConfig.Rank = 2;
  if (HAL_ADC_ConfigChannel(&hadc1, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN ADC1_Init 2 */

  /* USER CODE END ADC1_Init 2 */

}

/**
  * @brief TIM2 Initialization Function
  * @param None
  * @retval None
  */
static void MX_TIM2_Init(void)
{

  /* USER CODE BEGIN TIM2_Init 0 */

  /* USER CODE END TIM2_Init 0 */

  TIM_ClockConfigTypeDef sClockSourceConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};
  TIM_OC_InitTypeDef sConfigOC = {0};

  /* USER CODE BEGIN TIM2_Init 1 */

  /* USER CODE END TIM2_Init 1 */
  htim2.Instance = TIM2;
  htim2.Init.Prescaler = 0;
  htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim2.Init.Period = 4199;
  htim2.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim2.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
  if (HAL_TIM_Base_Init(&htim2) != HAL_OK)
  {
    Error_Handler();
  }
  sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
  if (HAL_TIM_ConfigClockSource(&htim2, &sClockSourceConfig) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_Init(&htim2) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim2, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sConfigOC.OCMode = TIM_OCMODE_PWM1;
  sConfigOC.Pulse = 0;
  sConfigOC.OCPolarity = TIM_OCPOLARITY_HIGH;
  sConfigOC.OCFastMode = TIM_OCFAST_DISABLE;
  if (HAL_TIM_PWM_ConfigChannel(&htim2, &sConfigOC, TIM_CHANNEL_1) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_ConfigChannel(&htim2, &sConfigOC, TIM_CHANNEL_3) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM2_Init 2 */

  /* USER CODE END TIM2_Init 2 */
  HAL_TIM_MspPostInit(&htim2);

}

/**
  * @brief TIM4 Initialization Function
  * @param None
  * @retval None
  */
static void MX_TIM4_Init(void)
{

  /* USER CODE BEGIN TIM4_Init 0 */

  /* USER CODE END TIM4_Init 0 */

  TIM_Encoder_InitTypeDef sConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM4_Init 1 */

  /* USER CODE END TIM4_Init 1 */
  htim4.Instance = TIM4;
  htim4.Init.Prescaler = 0;
  htim4.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim4.Init.Period = 65535;
  htim4.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim4.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  sConfig.EncoderMode = TIM_ENCODERMODE_TI12;
  sConfig.IC1Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC1Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC1Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC1Filter = 0;
  sConfig.IC2Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC2Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC2Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC2Filter = 0;
  if (HAL_TIM_Encoder_Init(&htim4, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim4, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM4_Init 2 */

  /* USER CODE END TIM4_Init 2 */

}

/**
  * @brief TIM8 Initialization Function
  * @param None
  * @retval None
  */
static void MX_TIM8_Init(void)
{

  /* USER CODE BEGIN TIM8_Init 0 */

  /* USER CODE END TIM8_Init 0 */

  TIM_Encoder_InitTypeDef sConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM8_Init 1 */

  /* USER CODE END TIM8_Init 1 */
  htim8.Instance = TIM8;
  htim8.Init.Prescaler = 0;
  htim8.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim8.Init.Period = 65535;
  htim8.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim8.Init.RepetitionCounter = 0;
  htim8.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  sConfig.EncoderMode = TIM_ENCODERMODE_TI12;
  sConfig.IC1Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC1Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC1Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC1Filter = 0;
  sConfig.IC2Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC2Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC2Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC2Filter = 0;
  if (HAL_TIM_Encoder_Init(&htim8, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim8, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM8_Init 2 */

  /* USER CODE END TIM8_Init 2 */

}

/**
  * @brief USART1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART1_UART_Init(void)
{

  /* USER CODE BEGIN USART1_Init 0 */

  /* USER CODE END USART1_Init 0 */

  /* USER CODE BEGIN USART1_Init 1 */

  /* USER CODE END USART1_Init 1 */
  huart1.Instance = USART1;
  huart1.Init.BaudRate = 115200;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX_RX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART1_Init 2 */

  /* USER CODE END USART1_Init 2 */

}

/**
  * Enable DMA controller clock
  */
static void MX_DMA_Init(void)
{

  /* DMA controller clock enable */
  __HAL_RCC_DMA2_CLK_ENABLE();

  /* DMA interrupt init */
  /* DMA2_Stream7_IRQn interrupt configuration */
  HAL_NVIC_SetPriority(DMA2_Stream7_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(DMA2_Stream7_IRQn);

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
  /* USER CODE BEGIN MX_GPIO_Init_1 */

  /* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOE_CLK_ENABLE();
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOF_CLK_ENABLE();
  __HAL_RCC_GPIOH_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOF, LED0_Pin|LED1_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOB, AIN1_Pin|AIN2_Pin|BIN1_Pin|BIN2_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pins : KEY2_Pin KEY1_Pin KEY0_Pin */
  GPIO_InitStruct.Pin = KEY2_Pin|KEY1_Pin|KEY0_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_INPUT;
  GPIO_InitStruct.Pull = GPIO_PULLUP;
  HAL_GPIO_Init(GPIOE, &GPIO_InitStruct);

  /*Configure GPIO pins : LED0_Pin LED1_Pin */
  GPIO_InitStruct.Pin = LED0_Pin|LED1_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOF, &GPIO_InitStruct);

  /*Configure GPIO pins : AIN1_Pin AIN2_Pin BIN1_Pin BIN2_Pin */
  GPIO_InitStruct.Pin = AIN1_Pin|AIN2_Pin|BIN1_Pin|BIN2_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

  /* USER CODE BEGIN MX_GPIO_Init_2 */

  /* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
