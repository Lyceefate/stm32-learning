#include "cmd.h"
#include <string.h>
#include <stdlib.h>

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

        result.value = (float)atof(line + 6);

        if (!(result.value >= 0.0f && result.value <= 200.0f))
        {
            result.status = CMD_INVALID_PARAM;
        }
    }
    /* B轴调速 */
    else if (strncmp(line, "speedb ", 7) == 0)
    {
        result.type = CMD_SPEED_B;

        result.value = (float)atof(line + 7);

        if (!(result.value >= 0.0f && result.value <= 200.0f))
        {
            result.status = CMD_INVALID_PARAM;
        }
    }
    return result;
}
