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
#include <string.h>
#include <stdlib.h>
#include "encoder.h"
#include "motor.h"
#include "power.h"
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
typedef struct {
  float kp, ki, kd;
  float integral;     // 误差累计
  float last_error;   // 上次误差，给 D 用
  float out_min, out_max;
  float integral_max;
} PID_t;
typedef struct {
  uint32_t ms;      // 从什么时候开始“不转还硬推”
  uint8_t  active;  // 1 = 恢复软启动中
  uint8_t  ok_cnt;  // 连续几帧到 70% 目标
} StallGuard_t;
/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define RPM_TO_PWM     12.7f   /* 空载标定：1 RPM 约 12.7 个 pwm（65→840、100→1268） */
#define RESTART_RATIO  0.7f    /* 软启动把转速带到目标的 70% 再交回 PID */
#define FAULT_TEST_ENABLE  0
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

/* USER CODE BEGIN PV */
float target_rpm = 65.0f;   // 目标转速
float actual_rpm = 0.0f;    // 实际转速
float target_rpm_b = 65.0f;
float actual_rpm_b = 0.0f;
Encoder_t enc_a;   /* A 电机 = TIM4 */
Encoder_t enc_b;   /* B 电机 = TIM8 */
char    rx_buf[32];          // 收到的一行命令
uint8_t rx_len = 0;          // 当前攒了几个字节
uint8_t rx_byte = 0;         // 中断里收的单字节
volatile uint8_t cmd_ready = 0;  // 收到一行了
PID_t pid_a = {
  .kp = 20.0f, .ki = 0.45f, .kd = 0.0f,
  .integral = 0.0f, .last_error = 0.0f,
  .out_min = 0.0f, .out_max = 4199.0f,
  .integral_max = 12000.0f,
};

PID_t pid_b = {
  .kp = 20.0f, .ki = 0.45f, .kd = 0.0f,
  .integral = 0.0f, .last_error = 0.0f,
  .out_min = 0.0f, .out_max = 4199.0f,
  .integral_max = 12000.0f,
};
StallGuard_t sg_a = {0};
StallGuard_t sg_b = {0};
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
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART1_UART_Init(void);
static void MX_TIM2_Init(void);
static void MX_TIM4_Init(void);
static void MX_TIM8_Init(void);
static void MX_ADC1_Init(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */
int __io_putchar(int ch)
{
  HAL_UART_Transmit(&huart1, (uint8_t *)&ch, 1, HAL_MAX_DELAY);  // 把 1 个字节丢给串口
  return ch;
}


float pid_calc(PID_t *p, float target, float actual)
{
  /* 零目标停机：清除PI历史状态，禁止残余PWM输出 */
  if (target == 0.0f)
  {
    p->integral = 0.0f;
    p->last_error = 0.0f;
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
/* 失速保护：读数≈0 但输出已经很大（12V 断了/堵转）持续 1 s →
   进入恢复软启动：输出先固定成目标稳态占空比（只会一阶爬到目标，不会冲），
   等 actual 到目标的 70% 且连续 3 帧，就按交接瞬间的输出反算积分，平滑交回 PID。
   （等 12V 电源检测接进来，这里拆成 断电 / 恢复 / 正常 / 故障 四个判据） */
float stall_guard(StallGuard_t *sg, PID_t *p, float target, float actual, float pwm_now)
{
  if (sg->active)
  {
    if (target < 1.0f)                       /* 目标为 0：直接停 */
    {
      sg->active = 0; sg->ok_cnt = 0; sg->ms = 0;
      p->integral = 0.0f;
      return 0.0f;
    }

    if (actual >= RESTART_RATIO * target) sg->ok_cnt++;
    else                                  sg->ok_cnt = 0;

    if (sg->ok_cnt >= 3)                     /* 到 70% 目标，连续 3 帧 → 反算积分接管 */
    {
      float err  = target - actual;
      float want = RPM_TO_PWM * target;      /* 这一刻希望保持的输出 */
      float I    = (want - p->kp * err) / p->ki;
      if (I < 0.0f) I = 0.0f;
      if (I > p->integral_max) I = p->integral_max;
      p->integral  = I;
      p->last_error = err;
      sg->active = 0; sg->ok_cnt = 0; sg->ms = 0;
      return want;                           /* 这一帧仍用软启动输出，下一帧才交给 PID */
    }

    p->integral = 0.0f;                      /* 软启动期间积分不进也不涨 */
    return RPM_TO_PWM * target;
  }

  /* 触发条件搬到 power 模块的故障判据（有电、actual≈0、pwm>600 持续 1s → FAULT）。
     这里只保留软启动执行，sg->active 由主循环在「恢复供电」时置 1。 */
  (void)actual;
  (void)pwm_now;
  return -1.0f;
}
/* 单轴复位：停机、清目标、清控制器状态、解除故障 */
static void Axis_Reset(Motor_t *motor,
                       MotorFault_t *fault,
                       PID_t *pid,
                       StallGuard_t *sg,
                       float *target)
{
  /* 立即停止该轴输出 */
  Motor_Stop(motor, 0);

  /* 目标转速归零 */
  *target = 0.0f;

  /* 清除PI历史状态 */
  pid->integral = 0.0f;
  pid->last_error = 0.0f;

  /* 清除软启动状态 */
  sg->active = 0;
  sg->ok_cnt = 0;
  sg->ms = 0;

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
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART1)
  {
    if (rx_byte == '\r' || rx_byte == '\n')
    {
      if (rx_len > 0)
      {
        rx_buf[rx_len] = '\0';   // 字符串收尾
        cmd_ready = 1;           // 告诉主循环：有一行了
      }
    }
    else if (rx_len < 31)
    {
      rx_buf[rx_len++] = rx_byte;
    }
    HAL_UART_Receive_IT(&huart1, &rx_byte, 1);  // 重新武装，等下个字节
  }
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

  uint32_t last_time = HAL_GetTick();
  HAL_UART_Receive_IT(&huart1, &rx_byte, 1);
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {

	    if (HAL_GetTick() - last_time >= 50)
	    {
	      last_time = HAL_GetTick();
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

	        pid_a.integral = 0.0f;
	        pid_b.integral = 0.0f;
	      }
	      else
	      {
	        /* 4. 恢复供电，仅允许无故障轴软启动 */
	        if (Power_TakeRestart(&pwr))
	        {
	          if (!fault_a.locked)
	          {
	            sg_a.active = 1;
	            sg_a.ok_cnt = 0;
	            sg_a.ms = 0;

	            pid_a.integral = 0.0f;
	          }

	          if (!fault_b.locked)
	          {
	            sg_b.active = 1;
	            sg_b.ok_cnt = 0;
	            sg_b.ms = 0;

	            pid_b.integral = 0.0f;
	          }
	        }

	        /* 5. A轴独立控制 */
	        if (fault_a.locked)
	        {
	          Motor_Stop(&motor_a, 1);

	          pid_a.integral = 0.0f;
	          pid_a.last_error = 0.0f;

	          sg_a.active = 0;
	          sg_a.ok_cnt = 0;
	          sg_a.ms = 0;
	        }
	        else
	        {
	          float out_a = pid_calc(&pid_a,
	                                 target_rpm,
	                                 actual_rpm);

	          float hold_a = stall_guard(&sg_a,
	                                     &pid_a,
	                                     target_rpm,
	                                     actual_rpm,
	                                     (float)pwm_a_now);

	          if (hold_a >= 0.0f)
	          {
	            out_a = hold_a;
	          }

	          Motor_SetDuty(&motor_a, (int16_t)out_a);
	        }

	        /* 6. B轴独立控制 */
	        if (fault_b.locked)
	        {
	          Motor_Stop(&motor_b, 1);

	          pid_b.integral = 0.0f;
	          pid_b.last_error = 0.0f;

	          sg_b.active = 0;
	          sg_b.ok_cnt = 0;
	          sg_b.ms = 0;
	        }
	        else
	        {
	          float out_b = pid_calc(&pid_b,
	                                 target_rpm_b,
	                                 actual_rpm_b);

	          float hold_b = stall_guard(&sg_b,
	                                     &pid_b,
	                                     target_rpm_b,
	                                     actual_rpm_b,
	                                     (float)pwm_b_now);

	          if (hold_b >= 0.0f)
	          {
	            out_b = hold_b;
	          }

	          Motor_SetDuty(&motor_b, (int16_t)out_b);
	        }
	      }
    }

    static uint32_t last_plot = 0;
    if (HAL_GetTick() - last_plot >= 50)
    {
      last_plot = HAL_GetTick();
      /* actual 打一位小数：用整数拼出小数点，不依赖浮点 printf（新库默认不链） */
      int32_t a10 = (int32_t)(actual_rpm * 10.0f + 0.5f);
      int32_t b10 = (int32_t)(actual_rpm_b * 10.0f + 0.5f);
      if (a10 < 0) a10 = 0;
      if (b10 < 0) b10 = 0;

      /* 12列遥测：双轴控制数据 + 电源状态 + 独立故障 */
      printf("%d,%d.%d,%d,%d,%d,%d.%d,%d,%d,%d,%d,%d,%d\n",
             (int)target_rpm,
             (int)(a10 / 10), (int)(a10 % 10),
             (int)__HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_1),
             (int)pid_a.integral,
             (int)target_rpm_b,
             (int)(b10 / 10), (int)(b10 % 10),
             (int)pwr.state,
             (int)__HAL_TIM_GET_COMPARE(&htim2, TIM_CHANNEL_3),
             (int)pid_b.integral,
             (int)fault_a.locked,
             (int)fault_b.locked,
             (int)raw12_now);
    }
    if (cmd_ready)
    {
      cmd_ready = 0;


      if (strncmp(rx_buf, "speed ", 6) == 0)
      {
    	  if (fault_a.locked)
    	      printf("ERR A fault, send reseta\r\n");
        else
        {
          float v = (float)atof(rx_buf + 6);
          if (v >= 0.0f && v <= 200.0f)
          {
            target_rpm = v;
            printf("OK speed=%d\r\n", (int)v);
          }
          else printf("ERR speed 0~200\r\n");
        }
      }
      else if (strcmp(rx_buf, "led on") == 0)
      {
        HAL_GPIO_WritePin(LED0_GPIO_Port, LED0_Pin, GPIO_PIN_RESET);
        printf("LED ON\r\n");
      }
      else if (strcmp(rx_buf, "led off") == 0)
      {
        HAL_GPIO_WritePin(LED0_GPIO_Port, LED0_Pin, GPIO_PIN_SET);
        printf("LED OFF\r\n");
      }
      else if (strcmp(rx_buf, "help") == 0)
      {
    	  printf("cmds: speed <0-200> | speedb <0-200> | "
    	         "reseta | resetb | reset | reboot | "
    	         "led on | led off | help\r\n");
      }
      else if (strncmp(rx_buf, "speedb ", 7) == 0)
    {
    	  if (fault_b.locked)
    	      printf("ERR B fault, send resetb\r\n");
      else
      {
        float v = (float)atof(rx_buf + 7);
        if (v >= 0.0f && v <= 200.0f)
        {
          target_rpm_b = v;
          printf("OK speedb=%d\r\n", (int)v);
        }
        else printf("ERR speedb 0~200\r\n");
      }
    }
      /* A轴单独复位 */
      else if (strcmp(rx_buf, "reseta") == 0)
      {
        Axis_Reset(&motor_a,
                   &fault_a,
                   &pid_a,
                   &sg_a,
                   &target_rpm);

        printf("OK reseta\r\n");
      }

      /* B轴单独复位 */
      else if (strcmp(rx_buf, "resetb") == 0)
      {
        Axis_Reset(&motor_b,
                   &fault_b,
                   &pid_b,
                   &sg_b,
                   &target_rpm_b);

        printf("OK resetb\r\n");
      }

      /* 双轴全局复位 */
      else if (strcmp(rx_buf, "reset") == 0)
      {
        Axis_Reset(&motor_a,
                   &fault_a,
                   &pid_a,
                   &sg_a,
                   &target_rpm);

        Axis_Reset(&motor_b,
                   &fault_b,
                   &pid_b,
                   &sg_b,
                   &target_rpm_b);

        printf("OK reset\r\n");
      }
      else if (strcmp(rx_buf, "reboot") == 0)
      {
        printf("reboot\r\n");
        HAL_Delay(20);
        NVIC_SystemReset();
      }
#if FAULT_TEST_ENABLE
      else if (strcmp(rx_buf, "testa") == 0)
      {
        if (!fault_a.locked &&
            pwr.state == PWR_NORMAL &&
            target_rpm > 1.0f &&
            actual_rpm > 1.0f &&
            Motor_GetDuty(&motor_a) > 600)
        {
          test_fault_a = 1;
          printf("OK test fault A\r\n");
        }
        else
        {
          printf("ERR test condition\r\n");
        }
      }
      else if (strcmp(rx_buf, "testb") == 0)
      {
        if (!fault_b.locked &&
            pwr.state == PWR_NORMAL &&
            target_rpm_b > 1.0f &&
            actual_rpm_b > 1.0f &&
            Motor_GetDuty(&motor_b) > 600)
        {
          test_fault_b = 1;
          printf("OK test fault B\r\n");
        }
        else
        {
          printf("ERR test condition\r\n");
        }
      }
#endif
      else printf("ERR: %s\r\n", rx_buf);

      rx_len = 0;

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
