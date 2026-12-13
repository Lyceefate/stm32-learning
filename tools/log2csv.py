#!/usr/bin/env python3
"""把串口/SerialPlot 录制的日志转成遥测 CSV。

兼容：
  - 4 列：target,actual,pwm,integral（v0.1 基线）
  - 6 列：target_a,actual_a,pwm_a,integral_a,target_b,actual_b（加了 speedb 之后）
  - 7 列：在 6 列基础上再加 state（0=NORMAL, 1=CUT, 2=FAULT，2026-12-12 加）
  - 混着命令回显的串口日志（OK speed=100 等会被滤掉）
  - 整数或小数（SerialPlot 导出为 65.000000）
  - 12 列：双轴独立故障保护版本
    target,actual,pwm,integral,target_b,actual_b,
    state,pwm_b,integral_b,fault_a,fault_b,raw12v
    state：0=NORMAL，1=CUT
    fault_a/fault_b：0=正常，1=故障锁定

用法：
    python log2csv.py 2026-12-12_pwr_cut_recover.log

输出同名 .csv，首列 t_ms = 样本序号 × 50（近似，从日志第一帧起算）
"""
import re
import sys
from pathlib import Path

NUM = r"-?\d+(?:\.\d+)?"
HEADERS = {
    4: [
        "t_ms", "target", "actual", "pwm", "integral"
    ],

    6: [
        "t_ms", "target", "actual", "pwm", "integral",
        "target_b", "actual_b"
    ],

    7: [
        "t_ms", "target", "actual", "pwm", "integral",
        "target_b", "actual_b", "state"
    ],

    12: [
        "t_ms", "target", "actual", "pwm", "integral",
        "target_b", "actual_b", "state",
        "pwm_b", "integral_b",
        "fault_a", "fault_b", "raw12v"
    ],
}


def fmt(v: float) -> str:
    return str(int(round(v))) if abs(v - round(v)) < 1e-6 else f"{v:g}"


def convert(log_path: Path) -> tuple[Path, int]:
    rows = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.replace("\r", "").strip()
        parts = [p.strip() for p in line.split(",")]
        if len(parts) in HEADERS and all(re.fullmatch(NUM, p) for p in parts):
            rows.append([float(p) for p in parts])

    if not rows:
        return log_path.with_suffix(".csv"), 0

    widths = {len(r) for r in rows}

    if len(widths) != 1:
        raise SystemExit(
            f"日志中存在不同列数的数据：{sorted(widths)}，"
            "请检查记录格式或分开转换"
        )

    ncol = len(rows[0])
    header = HEADERS[ncol]

    out = log_path.with_suffix(".csv")
    with out.open("w", encoding="utf-8", newline="") as f:
        f.write(",".join(header) + "\n")
        for i, r in enumerate(rows):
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
        print("没匹配到数据，请检查是否为4/6/7/12列逗号分隔的数值")
        sys.exit(1)
    print(f"转换完成: {csv_path.name}，共 {n} 帧，时长约 {n * 50 / 1000:.1f} s")
