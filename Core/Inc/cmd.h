#ifndef INC_CMD_H_
#define INC_CMD_H_

/*命令枚举*/
typedef enum
{
    CMD_UNKNOWN = 0,
    CMD_SPEED_A,
    CMD_SPEED_B,
    CMD_RESET_A,
    CMD_RESET_B,
    CMD_RESET,
    CMD_REBOOT,
    CMD_LED_ON,
    CMD_LED_OFF,
    CMD_HELP,
    CMD_TEST_A,
    CMD_TEST_B,
    CMD_STAT,
    CMD_STAT_RESET,
    CMD_TXSTAT,
    CMD_TXSTAT_RESET,

} CMD_Type_t;

/* 命令解析状态 */
typedef enum
{
    CMD_OK = 0,             /* 参数合法 */
    CMD_INVALID_FORMAT,     /* 参数格式错误 */
    CMD_OUT_OF_RANGE,       /* 参数超出允许范围 */

} CMD_Status_t;

/* 命令解析结果 */
typedef struct
{
    CMD_Type_t type;       /* 命令类型 */
    float value;           /* 命令参数 */
    CMD_Status_t status;   /* 解析状态 */

} CMD_Result_t;

/*声明解析函数*/
CMD_Result_t CMD_Parse(const char *line);


#endif /* INC_CMD_H_ */
