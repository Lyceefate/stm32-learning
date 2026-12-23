# 遥测与控制周期同步验证

2026-12-23 · STM32F407 · 基线 e6383af

独立计时的断电记录中有 69 次控制编号重复和 69 个编号缺失。将遥测移到两轴控制更新之后，同步调度的两次记录共 2,960 帧，各自内部编号连续。正式固件恢复 12 列协议。DMA 队列处理仍在 50 ms 控制分支之外。

## 13 列对照实验

临时在原有遥测末尾添加 `control_stats.count`（%lu，参数转为 unsigned long）。记录期间不执行 `stat reset` 或重启。按相邻编号差统计，0 为重复，1 为连续，2 为缺少一个编号。三组均未出现其他差值。

| 原始记录 | 帧数 | 编号范围 | 重复 | 缺失 | 前 12 列相同的相邻对 | 发送统计 |
|---|---:|---:|---:|---:|---:|---|
| [独立计时，断电](../../evidence/csv/2026-12-23_telemetry_independent.log) | 1229 | 298–1526 | 69 | 69 | 319 | [截图](../../evidence/plots/2026-12-23_telemetry_independent_txstat.png) |
| [同步，断电](../../evidence/csv/2026-12-23_telemetry_synchronized.log) | 1349 | 216–1564 | 0 | 0 | 309 | [截图](../../evidence/plots/2026-12-23_telemetry_synchronized_txstat.png) |
| [同步，运行](../../evidence/csv/2026-12-23_telemetry_synchronized_running.log) | 1611 | 4511–6121 | 0 | 0 | 20 | [截图](../../evidence/plots/2026-12-23_telemetry_synchronized_running_txstat.png) |

![横轴为各组帧序号，纵轴为相邻控制编号差](../../evidence/plots/2026-12-23_telemetry_sync.png)

独立计时组出现 306、307、307、309，重复与缺失抵消，单看总帧数无法发现。同步断电组仍有 309 对载荷相同，但编号均递增。三张截图的 full、format、drop 均为 0。运行组覆盖双轴 65 RPM、A 轴 100 RPM 与 B 轴 50 RPM，以及最终 reset。两轴全程未锁定。

结果支持独立调度导致遥测与控制更新错位的判断。编号连续无法证明每个控制周期精确为 50 ms。队列拥塞时仍允许主动跳过遥测，等待重启时暂停遥测入队。

## 12 列正式固件回归

| 轮次 | 接收回归 | 压力测试 | ok | full / format | 主动跳过遥测 |
|---|---|---|---:|---:|---:|
| 1 | [9 项，32 条回复，148 帧](../../evidence/uart/2026-12-23_143709_491404_uart_rx_burst.jsonl) | [250 条有序回复，94 帧](../../evidence/uart/2026-12-23_143722_315325_uart_tx_pressure.jsonl) | 345 | 0 / 0 | 24 |
| 2 | [9 项，32 条回复，148 帧](../../evidence/uart/2026-12-23_143851_144423_uart_rx_burst.jsonl) | [250 条有序回复，92 帧](../../evidence/uart/2026-12-23_143834_512041_uart_tx_pressure.jsonl) | 343 | 0 / 0 | 25 |

压力测试的帧数只计算统计清零确认与查询回复之间的遥测。第二轮成功入队 343 条，包含清零回复 1 条、测试回复 250 条和遥测 92 帧。此前 14:35:10 串口访问被拒绝，14:35:34 预检收到 13 列数据，两次均未发出测试命令，不计入回归。

## 离线复核

在仓库根目录执行 `python -B tools/verify_telemetry_sync.py`。脚本读取三份 LOG 和四份通过的 JSONL，重组串口消息并核对命令、回复、状态和计数。截图需人工复核。加 `--plot` 可用 Matplotlib 重绘对比图。13 列实验记录直接读取原始 LOG，无需经 log2csv 转换。
