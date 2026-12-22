# USART1 DMA 发送队列验证

2026-12-22 · STM32F407 · USART1 115200 8N1 · 电机 12 V 断开

[三版本控制周期对比](2026-12-22_uart_tx_dma_timing.md)记录了基线、单条命令和三连发的结果。以下三组实验验证回复顺序、接收回归和重启行为。控制周期测试早于新增 `txstat` 命令。所有结论限于各次记录的固件和负载。

## 实验一　发送队列压力

[压力测试脚本](../../tools/test_uart_tx_pressure.py)先检查断电遥测，发送 `reset` 将两轴目标清零，通过 `help` 核对协议，再发送 `txstat reset` 清零发送统计。后者保留队列内容。

每轮一次写入 122 字节，包含 22 条 help 和穿插其中的 q01、q02、q03。10 轮共收到 220 条帮助信息和 30 条预期的未知命令回复，顺序一致。[原始记录](../../evidence/uart/2026-12-22_221754_358981_uart_tx_pressure.jsonl)

```text
TXSTAT ok=342 full=0 format=0 drop=26
```

成功入队 342 条，包括清零确认 1 条、测试回复 250 条和遥测 91 帧。查询先读取统计快照，随后才将查询回复入队。队列可用 15 个位置，剩余不超过两个时主动跳过遥测，本轮跳过 26 帧。入队失败和格式化错误均为零。剩余不足两个位置时，主循环暂停解析新命令，继续处理发送。

## 实验二　串口接收回归

[回归脚本](../../tools/test_uart_rx_burst.py)共通过 28 个用例，收到 152 条回复、455 帧遥测。

|记录|用例数|回复数|遥测帧数|
|---|---:|---:|---:|
|[连续命令、分段和换行](../../evidence/uart/2026-12-22_223741_541712_uart_rx_burst.jsonl)|9|32|147|
|[超长行和嵌入零字节](../../evidence/uart/2026-12-22_223754_625265_uart_rx_invalid.jsonl)|12|20|185|
|[溢出与重新同步](../../evidence/uart/2026-12-22_223809_538075_uart_rx_overflow.jsonl)|7|100|123|

244 和 247 字节两次输入均先收到 4 条帮助信息及 q00 到 q41 共 46 条有序回复，随后各收到一次 `ERR rx overflow`。第一组接受下一条完整命令，第二组丢弃残余后缀再接受新命令。46 是本次观测值，新测试无需恰好重复这个数量。

## 实验三　积压时请求重启

[重启脚本](../../tools/test_uart_tx_reboot.py)先将两轴目标清零，再一次写入 74 字节，顺序为 12 条 help、reboot 和 qafter。电脑依次收到 12 条完整帮助信息和一条 reboot，未收到 qafter 的回复。重启后两轴目标恢复 65 RPM，脚本再次发送 reset，确认两轴目标归零。[原始记录](../../evidence/uart/2026-12-22_224406_974756_uart_tx_reboot.jsonl)

每条帮助回复含 CRLF 共 129 字节。12 条在 8N1 下的理论线时为 12 × 129 × 10 / 115200 = 134.375 ms。计入 8 字节重启回复后约 135.069 ms。主机写入返回到读到完整重启回复的记录间隔为 135.143 ms，包含主机和串口链路影响。固件在处理 reboot 时才开始计时，队列空闲或达到 500 ms 后复位。本次未人为阻断 DMA，未验证超时兜底分支。

**待修复的供电首帧。** 在 12 V 已断开的条件下，重启首帧 raw12=14、state=0，两轴 CCR 均为 1329，积分均为 65。第二帧进入断电状态，CCR 和积分归零。此项独立于串口验收，不能据此确认带电重启行为。

## 复核与复现

在仓库根目录运行 `python -B tools/verify_uart_tx_dma.py` 可离线回放三份控制周期记录及以上四份原始记录。脚本使用 Python 3.9+ 标准库，无需连接开发板。四份未完成的计时记录不计入通过结果。

真机复现时全程断开电机 12 V，保持 MCU 供电并关闭其他串口软件。以下命令按顺序单独运行。最后一项会重启控制器，如中断或失败，先检查双轴目标和供电状态。

```sh
python -B tools/test_uart_rx_timing_diag.py --port COM7
python -B tools/test_uart_tx_pressure.py --port COM7
python -B tools/test_uart_rx_burst.py --port COM7
python -B tools/test_uart_rx_burst.py --port COM7 --invalid
python -B tools/test_uart_rx_burst.py --port COM7 --overflow
python -B tools/test_uart_tx_reboot.py --port COM7
```
