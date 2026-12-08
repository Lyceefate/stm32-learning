#!/usr/bin/env python3
"""把串口/SerialPlot 录制的日志转成 4 列遥测 CSV。

兼容两种日志：
  1. 纯数字行（整数或小数，如 SerialPlot 导出的 65.000000,65.000000,838.000000,1887.000000）
  2. 混着命令回显的串口日志（OK speed=100 等会被滤掉）

用法：
    python log2csv.py 2026-12-08_step_65to100_ki045_run01.log

输出同名 .csv，列：t_ms,target,actual,pwm,integral
t_ms = 样本序号 × 50（近似，从日志第一帧起算）
"""
import re
import sys
from pathlib import Path

NUM = r"-?\d+(?:\.\d+)?"
PAT = re.compile(rf"^\s*({NUM})\s*,\s*({NUM})\s*,\s*({NUM})\s*,\s*({NUM})\s*$")


def fmt(v: float) -> str:
    return str(int(round(v))) if abs(v - round(v)) < 1e-6 else f"{v:g}"


def convert(log_path: Path) -> tuple[Path, int]:
    rows = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = PAT.match(line.replace("\r", ""))
        if m:
            rows.append(tuple(float(x) for x in m.groups()))

    out = log_path.with_suffix(".csv")
    with out.open("w", encoding="utf-8", newline="") as f:
        f.write("t_ms,target,actual,pwm,integral\n")
        for i, (target, actual, pwm, integral) in enumerate(rows):
            f.write(f"{i * 50},{fmt(target)},{fmt(actual)},{fmt(pwm)},{fmt(integral)}\n")
    return out, len(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法: python log2csv.py <日志文件.log>")
        sys.exit(1)
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"找不到文件: {path}")
        sys.exit(1)
    csv_path, n = convert(path)
    if n == 0:
        print("没匹配到任何数据行——先看日志里有没有 4 个数字一行（逗号分隔）")
        sys.exit(1)
    print(f"转换完成: {csv_path.name}，共 {n} 帧，时长约 {n * 50 / 1000:.1f} s")
