"""Offline replay of the 2026-12-23 captures. Use --plot to redraw with matplotlib."""
import argparse
import csv
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1] / 'evidence'
PREFIX = '2026-12-23_power_init_'
LOG = 'targetA,actualA,pwm,integral,targetB,actualB,state,pwm_b,integral_b,fault_a,fault_b,raw12v'
CSV = 't_ms,target,actual,pwm,integral,target_b,actual_b,state,pwm_b,integral_b,fault_a,fault_b,raw12v'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(name, ext, header):
    with (ROOT / 'csv' / (PREFIX + name + ext)).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        check(next(reader) == header.split(','), name + ext + ' header')
        return [list(map(float, row)) for row in reader]


def verify(name, size, start, stop):
    rows = read(name, '.csv', CSV)
    raw = read(name, '.log', LOG)
    check(len(rows) == len(raw) == size, name + ' length')
    recovery = name == 'recovery'
    for i, (r, data) in enumerate(zip(rows, raw)):
        at = f'{name} row {i+1}'
        check(len(data) == 12 and all(map(math.isfinite, data)) and r == [50*i] + data, at)
        target = 65 if recovery or start-2 <= i < stop else 0
        cut = (i < start or i >= stop) if recovery else start-2 <= i < start
        check(r[1] == r[5] == target and r[7] == int(cut) and r[10] == r[11] == 0, at)
        if cut or not target:
            check(r[3] == r[4] == r[8] == r[9] == 0, at + ' output')
        if start <= i < start+5:
            check(r[3] == r[8] == 825 and r[4] == r[9] == 0, at + ' soft start')
    check(all(r[12] > 2400 for r in rows[start-2:start+1]), 'confirmation')
    if recovery:
        check(all(r[12] <= 2400 for r in rows[:start-2]), 'early voltage')
        check(rows[stop-2][12] >= 500 and all(r[12] < 500 for r in rows[stop-1:stop+1]), 'cut')
    else:
        check(all(r[12] > 2400 for r in rows), 'reboot supply')
    end = 747 if recovery else stop  # exclude the falling supply
    for rpm, pwm, integ in [(2, 3, 4), (6, 8, 9)]:
        check(any(r[integ] > 0 and r[pwm] != 825 for r in rows[start:stop]), 'PI')
        avg = mean(r[rpm] for r in rows[end-200:end])
        expected = (64.976, 65.0515) if recovery else (64.98, 65.039)
        check(math.isclose(avg, expected[int(rpm == 6)]), 'steady RPM')
        check(rows[-1][rpm] == 0, 'final RPM')
    print(f'PASS {name}: {size} rows, first PWM {rows[start][0]:g} ms, stop {rows[stop][0]:g} ms')
    return rows


def plot(name, rows, start, stop):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FormatStrFormatter
    recovery = name == 'recovery'
    fig, axes = plt.subplots(3, 2, figsize=(12, 7.6), sharex='col')
    fig.subplots_adjust(left=.09, right=.965, top=.8, bottom=.14, hspace=.16, wspace=.22)
    ink, blue, orange, green = '#18324b', '#1266ad', '#c9501b', '#00806a'
    title = '12 V restoration and loss' if recovery else 'MCU reboot with 12 V present'
    fig.text(.09, .935, title, fontsize=19, weight='bold', color=ink)
    fig.text(.09, .888, 'STM32F407    /    65 RPM    /    23 DEC 2026', color=ink)
    for col, idx in enumerate([start, stop]):
        t = idx * .05
        subset = rows[idx-5:idx+17]
        x = [r[0]/1000 for r in subset]
        for j, ax in enumerate(axes[:, col]):
            ax.spines[:].set_visible(False)
            ax.set_facecolor('#f4f7fa')
            ax.grid(axis='y', color='#dce4eb')
            ax.tick_params(length=0, labelcolor=ink, labelsize=9)
            ax.set_xlim(x[0], x[-1])
            ax.axvline(t, color=ink, ls=':', lw=1.3)
            ax.set_ylabel(['ADC counts', 'PWM (CCR)', 'Speed (RPM)'][j], color=ink)
            for k, color, label in ([(12, green, '12 V ADC')] if not j else
                                    [(3 if j == 1 else 2, blue, 'Motor A'),
                                     (8 if j == 1 else 6, orange, 'Motor B')]):
                ax.plot(x, [r[k] for r in subset], color=color, label=label,
                        marker='o' if k not in (8, 6) else 'x', ms=4,
                        ls='--' if k in (8, 6) else '-', drawstyle='steps-post' if j == 1 else 'default')
            if j == 0:
                ax.set_ylim(0, 3000)
                ax.set_yticks([0, 500, 1500, 2400])
                ax.axhline(500 if col and recovery else 2400, color='#738599', ls='--', lw=.9)
                event = 'First PWM' if not col else ('Power cut confirmed' if recovery else 'Targets reset')
                ax.set_title(f'{event}   /   {t:.2f} s', loc='left', color=ink, weight='bold')
                if not col:
                    ax.axvspan(t-.1, t, color=green, alpha=.12)
                    ax.text(t+.03, 1450, '3 samples above 2400', color=green)
            elif j == 1:
                ax.set_ylim(-110, 2050 if col and recovery else 1100)
                ax.set_yticks([0, 825, 1800] if col and recovery else [0, 400, 825])
            else:
                ax.set_ylim(-4, 76)
                ax.axhline(65, color='#738599', ls=':', lw=.9)
                ax.set_xlabel('Nominal log time (s)', color=ink)
                ax.xaxis.set_major_formatter(FormatStrFormatter('%.2f'))
    fig.legend(axes[0, 0].lines[1:2] + axes[1, 0].lines[1:3],
               ['12 V ADC', 'Motor A', 'Motor B'], loc='upper right',
               bbox_to_anchor=(.975,.948), frameon=False, ncol=3)
    fig.text(.09, .038, 'Time reconstructed at 50 ms per row. Vertical dotted lines mark the observed output transitions.', color=ink)
    fig.savefig(ROOT / 'plots' / (PREFIX + name + '.png'), dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plot', action='store_true')
    args = parser.parse_args()
    for case, n, on, off in [('recovery', 979, 97, 753), ('reboot', 791, 90, 697)]:
        capture = verify(case, n, on, off)
        if args.plot:
            plot(case, capture, on, off)
    print('Experiment 1 is screenshot-only; inspect manually.')
