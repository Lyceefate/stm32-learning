# STM32F407 双电机闭环调速台

> 一句话：用 STM32F407 的两路正交编码器 + TIM PWM 驱动两台 JGB37-520 直流减速电机，实现两路独立 PI 速度闭环，带积分抗饱和、串口命令行与 50 ms 六列遥测。

## 硬件

| 件 | 型号 |
|---|---|
| 开发板 | STM32F407ZGT6 探索者（正点原子） |
| 电机 | JGB37-520，12V，1:30，标称 313 RPM，带霍尔编码器 ×2 |
| 驱动 | TB6612FNG ×2（STBY 接 5V） |
| 电源 | 12V 2A 适配器 → DC 母头转接线端子 |
| 串口 | CH340（USART1，115200） |

接线、引脚分配、供电路径见 [`docs/hardware/配置表.md`](docs/hardware/配置表.md)，实物见 `evidence/photos/`。

**接线三原则**：12V 只走端子粗线；5V 给 VCC/STBY；板子、两块 TB6612、12V 电源共地。

## 软件结构

- 控制：位置式 PI（kp=20, ki=0.45, kd=0），输出 TIM2 CH1/CH3 的 CCR（0–4199，20 kHz）
- 抗饱和：积分先算 `integral_next`，输出撞限幅就不提交；`integral_max=12000` 兜底
- 测速：TIM4（A 电机）/ TIM8（B 电机）编码器模式，1300 计数/圈（实测标定）
- 遥测：每 50 ms 打印 `target,actual,pwm,integral,target_b,actual_b`，actual 保留 1 位小数（v0.3 起），SerialPlot 直接画；命令 `speed <rpm>` / `speedb <rpm>` 分别设 A/B 目标
- 命令：USART1 中断收字节 → 主循环解析 `speed <rpm>` / `led` / `help`

## 编译与下载

1. 用 STM32CubeIDE（2.3.0）打开工程 `LED_Blink.ioc`
2. 重新生成代码时，自写逻辑都在 `/* USER CODE */` 区间内，不会被覆盖
3. Build → Debug 下载到板子
4. 打开串口助手/SerialPlot，115200 8N1

## 串口命令示例

```text
speed 100        # 两路目标都设 100 RPM
speed             # 查看当前目标
help              # 命令列表
```

## 关键结果（均注明测试条件）

- 65→100 RPM 阶跃：90% 爬升约 4.0 s（3 次：4.60/3.60/3.95 s；ki=0.45、50 ms/点、A 空载），无超调、无持续振荡
- 200 RPM 稳态：actual 200.4–201.9，pwm≈2440，integral 8307 不贴顶
- 人为 `out_max=1200`：PWM 卡 1200，actual 稳 93，integral 横在 3681（抗饱和生效）
- 轻载扰动（手指压轴 2–3 s）：actual 仍约 100，pwm 峰≈1400，integral 峰≈3100，松开回落
- 稳态复核（v0.3 一位小数遥测，A=100/B=65，45 s / 899 帧）：A 100.00、B 64.99，integral 2826 不漂；此前 99.33/64.42 的「偏低 0.6」是 printf 整数截断伪影
- 完整调参过程见工作区文档《调参记录表.md》（P2 抄进 `docs/tests/` 并改为仓库内链接）

## 证据入口

- `evidence/photos/` 接线实物
- `evidence/plots/` 阶跃波形截图与四通道机制图（run03）
- `evidence/csv/` 原始遥测与同名 `.log`（3 次阶跃复测、200 稳态、双电机异速、12-09 小数稳态复测）
- `docs/tests/证据盘点表.md` 现有/缺失证据一览

## 已知限制

- 低速（<30 RPM）测速分辨率差，波动大
- 死区补偿只做理论分析，未做实测对比
- 未做堵转/过流保护（靠 STBY 硬件急停）
- 串口协议为玩具级，无帧校验/超时重传
- 定版前 `main.c` 为单文件，重构见 P3
