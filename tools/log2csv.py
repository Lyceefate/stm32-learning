#!/usr/bin/env python3
"""把串口/SerialPlot 录制的日志转成遥测 CSV。

兼容：
  - 4 列：target,actual,pwm,integral（v0.1 基线）
  - 6 列：target_a,actual_a,pwm_a,integral_a,target_b,actual_b（加了 speedb 之后）
  - 混着命令回显的串口日志（OK speed=100 等会被滤掉）
  - 整数或小数（SerialPlot 导出为 65.000000）

用法：
    python log2csv.py 2026-12-08_step_65to100_ki045_run01.log

输出同名 .csv，首列 t_ms = 样本序号 × 50（近似，从日志第一帧起算）
"""
import re
import sys
from pathlib import Path

NUM = r"-?\d+(?:\.\d+)?"


def fmt(v: float) -> str:
    return str(int(round(v))) if abs(v - round(v)) < 1e-6 else f"{v:g}"


def convert(log_path: Path) -> tuple[Path, int]:
    rows = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.replace("\r", "").strip()
        parts = [p.strip() for p in line.split(",")]
        if len(parts) in (4, 6) and all(re.fullmatch(NUM, p) for p in parts):
            rows.append([float(p) for p in parts])

    ncol = 6 if any(len(r) == 6 for r in rows) else 4
    header = ["t_ms", "target", "actual", "pwm", "integral"]
    if ncol == 6:
        header += ["target_b", "actual_b"]

    out = log_path.with_suffix(".csv")
    with out.open("w", encoding="utf-8", newline="") as f:
        f.write(",".join(header) + "\n")
        for i, r in enumerate(rows):
            if len(r) != ncol:
                r = r + [float("nan")] * (ncol - len(r))
            f.write(f"{i * 50}," + ",".join(fmt(v) for v in r) + "\n")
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
        print("没匹配到任何数据行——先看日志里是不是 4 或 6 个数字一行（逗号分隔）")
        sys.exit(1)
    print(f"转换完成: {csv_path.name}，共 {n} 帧，时长约 {n * 50 / 1000:.1f} s")
