"""Read-only checks for the two archived December 2026 validation captures."""
import argparse
import csv
from math import isfinite
from pathlib import Path
from statistics import mean
import sys

CSV = "t_ms,target,actual,pwm,integral,target_b,actual_b,state,pwm_b,integral_b,fault_a,fault_b,raw12v"
LOG = "targetA,actualA,pwm,integral,targetB,actualB,state,pwm_b,integral_b,fault_a,fault_b,raw12v"

# 记录起点(ms)、两轴目标显示值、两轴故障位。仅适用于本批存档。
SPEED = [
    (0, 0, 0, 0, 0), (4700, 65.5, 0, 0, 0), (28800, 65.5, 65.5, 0, 0),
    (52750, 87.7, 65.5, 0, 0), (72400, 87.7, 50.3, 0, 0),
    (156600, 66, 50.3, 0, 0), (166350, 66, 65.5, 0, 0),
    (193900, 0, 65.5, 0, 0), (199050, 0, 0, 0, 0),
]
FAULT = [
    (0, 65, 65, 0, 0), (33100, 65, 65, 1, 0), (65200, 65, 87.7, 1, 0),
    (85200, 65, 87.7, 1, 1), (122600, 0, 87.7, 0, 1),
    (128600, 65.5, 87.7, 0, 1), (140500, 65.5, 0, 0, 0),
    (144350, 65.5, 65.5, 0, 0), (167900, 0, 0, 0, 0),
]
# 列号含 t_ms，从零开始。依次为目标、实测、CCR、积分和故障位。
AXES = {"A": (1, 2, 3, 4, 10), "B": (5, 6, 8, 9, 11)}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, header, count):
    fields = header.split(",")
    result = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        check(next(rows, None) == fields, f"{path.name}: header mismatch")
        for n, cells in enumerate(rows, 2):
            loc = f"{path.name}:{n}"
            check(len(cells) == len(fields), f"{loc}: column count")
            try:
                row = tuple(map(float, cells))
            except ValueError as exc:
                raise ValueError(f"{loc}: invalid number") from exc
            check(all(map(isfinite, row)), f"{loc}: non-finite value")
            result.append(row)
    check(len(result) == count, f"{path.name}: {len(result)} frames, expected {count}")
    return result


def audit(stem, count, stages, restarts):
    rows = read(stem.with_suffix(".csv"), CSV, count)
    log = read(stem.with_suffix(".log"), LOG, count)
    changes = {ms: state for ms, *state in stages}
    fields = LOG.split(",")
    for i, (r, raw) in enumerate(zip(rows, log)):
        ms = i * 50
        loc = f"{stem.name} line {i+2} ({ms} ms)"
        check(r[0] == ms, f"{loc}: t_ms")
        for field, x, y in zip(fields, r[1:], raw):
            check(x == y, f"{loc}: {field} CSV={x} LOG={y}")
        if ms in changes:
            expected = changes[ms]
        check([r[1], r[5], r[10], r[11]] == expected, f"{loc}: target or fault")
        check(r[7] == 0 and 2400 < r[12] <= 4095, f"{loc}: power")
        for axis, (q, v, p, h, lock) in AXES.items():
            check(0 <= r[p] <= 4199 and abs(r[h]) <= 12000, f"{loc}: {axis} limits")
            if r[lock] or not r[q]:
                # speed 0 的 A 目标变化帧仍显示前一拍输出，下一帧起必须清零。
                if stages is SPEED and axis == "A" and ms == 193900:
                    check((r[p], r[h]) == (830, 1907), f"{loc}: A transition")
                else:
                    check(r[p] == r[h] == 0, f"{loc}: {axis} residual CCR/integral")
            elif ms >= restarts[axis]:
                check(r[p] > 0 and r[h] > 0, f"{loc}: {axis} unexpected zero")
            elif i and rows[i-1][q] == 0:
                check(r[p] == r[h] == 0, f"{loc}: {axis} early output")
            else:
                check(r[p] > 0, f"{loc}: {axis} interrupted")
    for axis, ms in restarts.items():
        q, v, p, h, lock = AXES[axis]
        i = ms // 50
        r = rows[i]
        check(rows[i-1][p] == 0 and (r[q], r[v], r[p], r[h]) == (65.5, 0, 1339, 65),
              f"{stem.name}: {axis} first output at {ms} ms")
    check(not any(rows[-1][1:12]), f"{stem.name}: final stop")
    print(f"PASS {stem.name}: {count} frames; A/B restart CCR=1339")
    return rows


def report(rows, start, end):
    window = rows[start//50:end//50]
    x, y = [mean(r[k] for r in window) for k in (2, 6)]
    print(f"  [{start/1000:.2f}, {end/1000:.2f}) s: {len(window)} frames, mean RPM {x:.3f}/{y:.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "evidence/csv")
    folder = parser.parse_args().folder
    speed = audit(folder / "2026-12-17_cmd_validation_speed", 4037, SPEED,
                  {"A": 4700, "B": 28850})
    report(speed, 97400, 156600)
    report(speed, 188900, 193900)
    fault = audit(folder / "2026-12-18_cmd_validation_fault", 3430, FAULT,
                  {"A": 128650, "B": 144400})
    counts = [sum(r[10] for r in fault), sum(r[11] for r in fault),
              sum(r[10]*r[11] for r in fault)]
    check(counts == [1790, 1106, 748], f"lock counts: {counts}")
    report(fault, 80200, 85200)
    report(fault, 162900, 167900)
    print("PASS 7467 frames; locked A/B/both = 1790/1106/748. Check screenshots separately.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit(f"FAIL: {exc}")
