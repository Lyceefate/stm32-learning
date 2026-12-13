# STM32F407 双电机闭环调速台

两台 JGB37-520 编码器减速电机共用 12 V 电源，各自通过位置式 PI 调速。单轴反馈异常时，控制器锁定该轴，另一轴仍可调速。电机电源中断时，两轴停止输出。供电恢复后，只有未锁定的轴可以自动起转。

[硬件接线与参数](docs/hardware/配置表.md) · [五组真机实验](docs/tests/2026-12-13_dual_fault.md) · [调参记录](docs/tests/调参记录表.md) · [台架照片](evidence/photos/2026-12-08_01_overview.jpg)

## 供电恢复后，故障轴会不会重新起转？

实验 4 中，A 轴在 8.70 s 锁定。控制板持续供电，电机母线在 14.10 s 进入断电状态，21.25 s 恢复。B 轴以 CCR 825 起转，A 轴仍保持零输出。直到 35.60 s 收到 `reseta`，A 轴才解锁，目标同时归零。

![A 轴锁定状态跨越 12 V 断电和恢复，B 轴单独恢复运行](evidence/plots/2026-12-13_dual_fault_A_cut_recover.png)

[查看原始数据](evidence/csv/2026-12-13_dual_fault_A_cut_recover.csv) · [查看命令与回复](evidence/plots/2026-12-13_dual_fault_A_cut_recover_commands.png)

## 台架验证

2026-12-13 完成 5 组回归，共 6,522 帧。实验 2～5 在真机上向故障检测函数注入零转速，PI 与遥测继续使用编码器实测值。这样可以观察保护动作后电机的减速过程。

| 场景 | 观察结果 |
|---|---|
| [双轴恢复供电](evidence/plots/2026-12-13_dual_fault_normal.png) | 目标均为 65 RPM，末 200 帧平均转速为 A 64.96、B 64.97 RPM |
| [A 轴锁定](evidence/plots/2026-12-13_dual_fault_A_inject.png) | 锁定当帧 A 的 PWM 和积分归零，约 200 ms 后反馈为零。B 可调至 100 RPM |
| [B 轴锁定](evidence/plots/2026-12-13_dual_fault_B_inject.png) | 锁定当帧 B 的 PWM 和积分归零，约 150 ms 后反馈为零。A 可调至 100 RPM |
| [锁定期间公共断电](evidence/plots/2026-12-13_dual_fault_A_cut_recover.png) | 供电恢复至手动复位的 14.35 s 内，A 保持锁定，B 单独运行 |
| [双轴锁定与全局复位](evidence/plots/2026-12-13_dual_fault_AB_reset.png) | 同时锁定的 363 帧内两轴 PWM、积分均为零。全局复位后目标归零，可分别重新启动 |

**测量口径**　时间按每帧 50 ms 估算。150～200 ms 指锁定至反馈首次为零的间隔。故障确认阈值设为 1,000 ms，未记录注入起点，无法用这些 CSV 精确测量确认延迟。转速按 [1,300 计数/圈](docs/tests/标定口径.md) 换算，均值不能代表绝对测速精度。

## 编译与运行

1. 在 STM32CubeIDE 2.3.0 中导入仓库根目录的现有工程 `LED_Blink`。工程已包含生成代码，外设配置见 [LED_Blink.ioc](LED_Blink.ioc)。
2. 在 [main.c](Core/Src/main.c) 检查 `FAULT_TEST_ENABLE`。本轮回归使用 `1`，常规运行建议设为 `0` 并重新构建。关闭宏只移除注入入口，仍保留实际故障检测。
3. 先断开电机 12 V，构建并下载固件。确认接线、固定电机并留出转动空间。**上电和 `reboot` 后两轴默认目标均为 65 RPM**，恢复电机供电可能自动起转。需要保持零目标时，先发送 `reset` 并核对遥测。
4. 连接 USART1，使用 115200、8N1、无流控。SerialPlot 选 ASCII、逗号分隔、12 通道。每次发送一行命令，使用 CR 或 LF 结束，收到回复后再发送下一条。

| 命令 | 行为 |
|---|---|
| `speed 100` / `speedb 65` | 分别设置 A / B，范围 0～200 RPM。锁定轴拒绝调速 |
| `reseta` / `resetb` | 清除指定轴的故障、目标、PWM、PI 历史和软启动状态，另一轴不变 |
| `reset` | 同时复位两轴，保留公共电源检测状态 |
| `reboot` | 重启 MCU，重新加载默认目标，RAM 中的锁定状态丢失 |
| `led on` / `led off` / `help` | 控制 LED0 或列出常规命令 |
| `testa` / `testb` | 仅测试构建可用。对应轴未锁定、供电正常、目标及转速均大于 1 RPM、CCR 大于 600 时接受注入 |

`speed` 需要数值参数，不支持查询。普通调速到零可能残留积分和非零 PWM。需要清零指定轴时用 `reseta` 或 `resetb`，注意这也会解除该轴的故障锁定。

## 控制链路

| 源码 | 职责 |
|---|---|
| [encoder.c](Core/Src/encoder.c) | TIM4 / TIM8 计数差分、16 位回绕处理、转速换算 |
| [motor.c](Core/Src/motor.c) | TIM2 两路 PWM、方向引脚、占空比限幅与停机 |
| [power.c](Core/Src/power.c) | ADC 轮询、公共电源状态、每轴独立计时和故障锁存 |
| [main.c](Core/Src/main.c) | 50 ms 控制循环、位置式 PI、恢复交接、串口命令与遥测 |

两轴各自维护积分、故障计时和软启动计数。输出越界时保留上次积分。恢复供电后，未锁定轴先按目标转速给定固定 PWM，达到目标的 70% 并连续保持 3 帧后反算积分，下一帧由 PI 接管。普通调速启动直接走 PI。

## 复核数据

[五组回归记录](docs/tests/2026-12-13_dual_fault.md) 包含每组日志、CSV、命令截图和波形。以下命令从项目根目录执行。转换会写入同名 CSV，重绘会更新五张同名 PNG，建议在副本中运行。

```sh
python tools/log2csv.py evidence/csv/2026-12-13_dual_fault_normal.log
python tools/plot_dual_fault.py
```

[转换脚本](tools/log2csv.py) 使用 Python 标准库，支持 4、6、7、12 列单一格式日志。[绘图脚本](tools/plot_dual_fault.py) 需要 Python 3.10+、NumPy、Matplotlib 和中文字体，限定本轮五组文件及事件时间。新实验需重新核对事件标注。

## 已知边界

- 零速反馈可能来自失速或编码器故障。软件注入验证了故障隔离逻辑，未验证真实机械堵转、过流保护或编码器掉线时的限速能力。
- 当 CCR 不超过 600 时，当前判据不会启动故障计时。低速区另受编码器量化和电机死区影响。
- 普通 PI 启动可能先上冲再回落。实验 5 中 A 轴曾从 59.1 降至 32.3 RPM，评估快速性时需同时观察后续稳定过程。
- 串口逐字节阻塞发送，接收使用单行缓冲区。控制与遥测分别轮询计时，未测量控制周期抖动。
