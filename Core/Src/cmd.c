#include "cmd.h"
#include <string.h>
#include <stdlib.h>
#include <errno.h>

/* 检查转速参数的数字格式 */
static int IsValidSpeedFormat(const char *start)
{
    const char *p = start;

    int dot_seen = 0;
    int int_digits = 0;
    int frac_digits = 0;

    /* 1. 跳过前导空格 */
    while (*p == ' ')
    {
        p++;
    }

    /* 2. 检查数字和小数点 */
    while (*p != '\0' && *p != ' ')
    {
        if (*p >= '0' && *p <= '9')
        {
            if (dot_seen == 1)
            {
                frac_digits++;
            }
            else
            {
                int_digits++;
            }
        }
        else if (*p == '.')
        {
            if (dot_seen == 1)
            {
                return 0;
            }

            dot_seen = 1;
        }
        else
        {
            return 0;
        }

        p++;
    }

    /* 3. 跳过尾部空格 */
    while (*p == ' ')
    {
        p++;
    }

    /* 4. 检查是否存在其他字符 */
    if (*p != '\0')
    {
        return 0;
    }

    /* 5. 检查整数部分是否合法 */
    if (int_digits == 0)
    {
        return 0;
    }

    /* 6. 检查小数部分是否合法 */
    if (dot_seen == 1 && frac_digits == 0)
    {
        return 0;
    }

    return 1;
}

/* 解析转速参数 */
static CMD_Status_t ParseSpeed(const char *start, float *out)
{
    char *end = NULL;

    /* 检查数字格式 */
    if (!IsValidSpeedFormat(start))
    {
        return CMD_INVALID_FORMAT;
    }

    /* 1. 清除上一次遗留的错误 */
    errno = 0;

    /* 2. 将字符串转换为浮点数 */
    float value = strtof(start, &end);

    /* 3. 判断是否成功解析出数字 */
    if (end == start)
    {
        return CMD_INVALID_FORMAT;
    }

    /* 4. 判断是否发生数值范围错误 */
    if (errno == ERANGE)
    {
        return CMD_OUT_OF_RANGE;
    }

    /* 5. 跳过尾部空格 */
    while (*end == ' ')
    {
        end++;
    }

    /* 6. 判断是否存在多余字符 */
    if (*end != '\0')
    {
        return CMD_INVALID_FORMAT;
    }

    /* 7. 检查转速范围 */
    if (!(value == 0.0f || ( value >=1.0f && value <= 200.0f)))
    {
        return CMD_OUT_OF_RANGE;
    }

    /* 8. 保存合法转速 */
    *out = value;

    return CMD_OK;
}

CMD_Result_t CMD_Parse(const char *line)
{
    CMD_Result_t result;

    result.type   = CMD_UNKNOWN;
    result.value  = 0.0f;
    result.status = CMD_OK;

    /* A轴复位 */
    if (strcmp(line, "reseta") == 0)
    {
        result.type = CMD_RESET_A;
    }
    /* B轴复位 */
    else if (strcmp(line, "resetb") == 0)
    {
        result.type = CMD_RESET_B;
    }
    /* 全局复位 */
    else if (strcmp(line, "reset") == 0)
    {
        result.type = CMD_RESET;
    }
    /* MCU重启 */
    else if (strcmp(line, "reboot") == 0)
    {
        result.type = CMD_REBOOT;
    }
    /* 点亮led灯 */
    else if (strcmp(line, "led on") == 0)
    {
        result.type = CMD_LED_ON;
    }
    /* 熄灭led灯 */
    else if (strcmp(line, "led off") == 0)
    {
        result.type = CMD_LED_OFF;
    }
    /* 帮助信息 */
    else if (strcmp(line, "help") == 0)
    {
        result.type = CMD_HELP;
    }
    /* A轴故障注入 */
    else if (strcmp(line, "testa") == 0)
    {
        result.type = CMD_TEST_A;
    }
    /* B轴故障注入 */
    else if (strcmp(line, "testb") == 0)
    {
        result.type = CMD_TEST_B;
    }
    /* A轴调速 */
    else if (strncmp(line, "speed ", 6) == 0)
    {
        result.type = CMD_SPEED_A;
        result.status = ParseSpeed(line + 6, &result.value);
    }
    /* B轴调速 */
    else if (strncmp(line, "speedb ", 7) == 0)
    {
        result.type = CMD_SPEED_B;
        result.status = ParseSpeed(line + 7, &result.value);
    }
    /* 查看控制周期统计结果 */
    else if (strcmp(line, "stat") == 0)
    {
        result.type = CMD_STAT;
    }
    /*  清空统计数据 */
    else if (strcmp(line, "stat reset") == 0)
    {
        result.type = CMD_STAT_RESET;
    }
    /* 查询串口发送统计 */
    else if (strcmp(line, "txstat") == 0)
    {
        result.type = CMD_TXSTAT;
    }
    /* 清空串口发送统计 */
    else if (strcmp(line, "txstat reset") == 0)
    {
        result.type = CMD_TXSTAT_RESET;
    }
    return result;
}
