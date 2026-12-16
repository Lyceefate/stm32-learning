"""Check the three archived CMD captures. No firmware or files are modified."""
import argparse
import csv
import math
import sys
from pathlib import Path
from statistics import mean

PREFIX = "2026-12-16_cmd_module_"
CSV = "t_ms,target,actual,pwm,integral,target_b,actual_b,state,pwm_b,integral_b,fault_a,fault_b,raw12v"
LOG = "targetA,actualA,pwm,integral,targetB,actualB,state,pwm_b,integral_b,fault_a,fault_b,raw12v"
# 固定证据的阶段起点（ms）、A/B 目标、A/B 锁定标志。时间来自采样序号。
CASES = {
    "speed": (3237, [
        (0, 0, 0, 0, 0), (2700, 65, 0, 0, 0), (27650, 65, 65, 0, 0),
        (53200, 100, 65, 0, 0), (73350, 100, 50, 0, 0),
        (120800, 65, 50, 0, 0), (140150, 65, 65, 0, 0),
    ]),
    "reset": (3257, [
        (0, 65, 65, 0, 0), (3400, 65, 50, 0, 0), (32350, 0, 50, 0, 0),
        (38550, 100, 50, 0, 0), (63900, 100, 0, 0, 0),
        (71350, 100, 65, 0, 0), (93500, 0, 0, 0, 0),
        (100250, 65, 0, 0, 0), (133650, 65, 65, 0, 0),
    ]),
    "fault": (3050, [
        (0, 65, 65, 0, 0), (8750, 65, 65, 1, 0), (25700, 65, 100, 1, 0),
        (54300, 65, 100, 1, 1), (90000, 0, 100, 0, 1),
        (96500, 65, 100, 0, 1), (104700, 65, 0, 0, 0),
        (124300, 65, 65, 0, 0), (148200, 0, 0, 0, 0),
    ]),
}
# 目标、实测转速、CCR、积分、锁定位的列号（从 0 开始）
AXES = {"A": (1, 2, 3, 4, 10), "B": (5, 6, 8, 9, 11)}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, header, size):
    fields = header.split(",")
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        check(next(reader, None) == fields, f"{path.name}: unexpected header")
        for line, cells in enumerate(reader, 2):
            where = f"{path.name}:{line}"
            check(len(cells) == len(fields), f"{where}: wrong column count")
            try:
                row = tuple(map(float, cells))
            except ValueError as exc:
                raise ValueError(f"{where}: invalid number") from exc
            check(all(map(math.isfinite, row)), f"{where}: non-finite number")
            rows.append(row)
    check(len(rows) == size, f"{path.name}: expected {size} frames, got {len(rows)}")
    return rows


def audit(folder, name, size, stages):
    stem = folder / (PREFIX + name)
    rows = read(stem.with_suffix(".csv"), CSV, size)
    log = read(stem.with_suffix(".log"), LOG, size)
    starts = {ms // 50: values for ms, *values in stages}
    fields = LOG.split(",")
    for i, (r, raw) in enumerate(zip(rows, log)):
        where = f"{name} line {i+2}, {i*50} ms"
        if i in starts:
            expected = starts[i]
        check(r[0] == i * 50, f"{where}: invalid t_ms")
        for key, x, y in zip(fields, r[1:], raw):
            check(x == y, f"{where}: {key} CSV={x} LOG={y}")
        check([r[1], r[5], r[10], r[11]] == expected, f"{where}: target or lock changed")
        check(r[7] == 0 and 2400 < r[12] <= 4095, f"{where}: power state or ADC")
        for axis, (q, v, p, h, lock) in AXES.items():
            check(0 <= r[p] <= 4199 and abs(r[h]) <= 12000, f"{where}: {axis} limits")
            if r[lock] or r[q] == 0:
                check(r[p] == r[h] == 0, f"{where}: {axis} residual CCR or integral")
            elif i and rows[i-1][q] == 0:
                # 控制与打印各自计时，目标变化和首次输出可相差一帧。
                j = i if r[p] else i + 1
                first = rows[j]
                check((first[v], first[p], first[h]) == (0, int(20.45*r[q]), r[q]),
                      f"{where}: {axis} PI restart")
                print(f"  {axis} restart {j/20:.2f}s CCR={first[p]:.0f} I={first[h]:.0f}")
            else:
                check(r[p] > 0, f"{where}: {axis} unexpected zero CCR")

    # 只用于本批已知记录的异常筛查，不作为控制器通用性能指标。
    for i, j in zip(starts, list(starts)[1:] + [size]):
        for axis, (q, v, p, h, lock) in AXES.items():
            rpm = [r[v] for r in rows[i:j]]
            if rows[i][lock] or not rows[i][q]:
                check(not any(rpm[20:]), f"{name} {i/20}s: {axis} motion after 1s")
            elif j-i >= 300:
                check(abs(mean(rpm[-100:])-rows[i][q]) < 1,
                      f"{name} {i/20}s: {axis} final 5s mean")
    if name == "fault":
        counts = (sum(r[10] for r in rows), sum(r[11] for r in rows),
                  sum(r[10]*r[11] for r in rows))
        check(counts == (1625, 1008, 714), "lock frame counts")
        print("  locked A/B/both: 1625/1008/714 frames")
    for start, end in {"speed": [(88350, 120800)], "reset": [(18400, 32350),
                       (32350, 38550), (63900, 71350)], "fault": [(49300, 54300),
                       (143200, 148200)]}[name]:
        window = rows[start//50:end//50]
        print(f"  [{start/1000:.2f}, {end/1000:.2f}) s mean RPM A/B: "
              f"{mean(r[2] for r in window):.3f}/{mean(r[6] for r in window):.3f}")
    print(f"PASS {name}: {size} frames, last t={rows[-1][0]/1000:.2f}s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "evidence/csv")
    args = parser.parse_args()
    for name, (size, stages) in CASES.items():
        audit(args.folder, name, size, stages)
    print("PASS 9544 frames. Check UART replies separately against the screenshots.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit(f"FAIL: {exc}")
