# 双电机独立故障保护回归记录

2026-12-13 · STM32F407ZGT6 · TIM2 双路 PWM · 编码器速度闭环 · 12 列遥测

本轮五组台架实验均满足各自的功能判据。控制板持续供电，公共断电仅切断电机 12 V。实验 2～5 对故障判据注入零速，PI 和遥测仍使用真实编码器反馈。实验未验证真实机械堵转、编码器物理断线或 MCU 重启后的锁存保持。

## 看图与复核

蓝色为 A 轴，橙色为 B 轴。速度图虚线为目标，两轴重合时曲线可能互相覆盖。状态条着色表示对应位为 1。PWM 记录的是定时器 CCR 读数，积分为整数截断值。实验 1 和 4 的 ADC 图中，红色虚线对应 500 和 2400 两个阈值。

时间按保留帧序号乘 50 ms 估算，事件取首个状态或目标变化帧。锁定到反馈首次为零的时间以锁定帧为起点，受采样周期和转速量化影响。没有注入时间戳，不能据此确认 1000 ms 判据的实际延迟。日志和 CSV 逐帧一致不能排除采集前丢帧。

## 1. 公共供电恢复

711 帧。5.70、5.75、5.80 s 的 ADC 读数分别为 2659、2645、2633。第三帧解除 CUT，两轴 PWM 均为 825。最后 200 帧 A、B 均速约 64.96、64.97 RPM。

[原始日志](../../evidence/csv/2026-12-13_dual_fault_normal.log) · [数据表](../../evidence/csv/2026-12-13_dual_fault_normal.csv)

![公共供电恢复](../../evidence/plots/2026-12-13_dual_fault_normal.png)

## 2. A 轴故障隔离

1703 帧。6.60 s 锁定 A，约 200 ms 后反馈为零。A 锁定期间 B 可以调速。58.20 s 单独复位 A，B 目标仍为 100 RPM。

[原始日志](../../evidence/csv/2026-12-13_dual_fault_A_inject.log) · [数据表](../../evidence/csv/2026-12-13_dual_fault_A_inject.csv) · [命令回复](../../evidence/plots/2026-12-13_dual_fault_A_inject_commands.png)

![A 轴故障隔离](../../evidence/plots/2026-12-13_dual_fault_A_inject.png)

## 3. B 轴故障隔离

1377 帧。6.50 s 锁定 B，约 150 ms 后反馈为零。B 锁定期间 A 可以调速。35.75 s 单独复位 B，A 目标仍为 100 RPM。

[原始日志](../../evidence/csv/2026-12-13_dual_fault_B_inject.log) · [数据表](../../evidence/csv/2026-12-13_dual_fault_B_inject.csv) · [命令回复](../../evidence/plots/2026-12-13_dual_fault_B_inject_commands.png)

![B 轴故障隔离](../../evidence/plots/2026-12-13_dual_fault_B_inject.png)

## 4. 单轴锁定跨越公共断电

1308 帧。8.70 s 锁定 A。14.10 s 确认断电，21.25 s 供电恢复，仅 B 轴以 PWM 825 起转。A 轴 PWM 保持零，35.60 s 手动复位后才解锁。断电确认前 B 轴 PWM 升至 1745，值得继续观察欠压阶段的输出。

[原始日志](../../evidence/csv/2026-12-13_dual_fault_A_cut_recover.log) · [数据表](../../evidence/csv/2026-12-13_dual_fault_A_cut_recover.csv) · [命令回复](../../evidence/plots/2026-12-13_dual_fault_A_cut_recover_commands.png)

![单轴锁定跨越公共断电](../../evidence/plots/2026-12-13_dual_fault_A_cut_recover.png)

## 5. 双轴锁定与全局复位

1423 帧。6.65 s 锁定 A，11.70 s 锁定 B。两轴共同锁定的 363 帧内，PWM 与积分均保持零。29.85 s 全局复位后两轴目标归零。34.20 s 和 40.60 s 分别重新启动 A、B。

[原始日志](../../evidence/csv/2026-12-13_dual_fault_AB_reset.log) · [数据表](../../evidence/csv/2026-12-13_dual_fault_AB_reset.csv) · [命令回复](../../evidence/plots/2026-12-13_dual_fault_AB_reset_commands.png)

![双轴锁定与全局复位](../../evidence/plots/2026-12-13_dual_fault_AB_reset.png)

## 后续验证

实验 5 中 A 轴重新启动后，转速曾从 59.1 回落到 32.3 RPM。比较启动方案时，同时统计首次到达时间与进入规定误差带后保持的时间。后续可加入 MCU 端注入、开始计时、故障确认三个时间戳。

## 重绘

在解压目录根部运行以下命令，需要 Python 3.10 及以上版本、NumPy、Matplotlib 和中文字体。脚本按本次五组固定文件名和事件时间校验，重绘会更新包内五张同名波形图。

~~~sh
python tools/plot_dual_fault.py
~~~
