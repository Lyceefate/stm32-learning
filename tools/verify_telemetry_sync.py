"""Replay 2026-12-23 telemetry experiments offline. Optional --plot needs matplotlib."""
import argparse
import csv
import json
from collections import Counter
from itertools import groupby
from math import isfinite
from pathlib import Path

from test_uart_rx_burst import CASES, HELP_REPLY
from test_uart_tx_pressure import PACKET, ROUNDS, validate

ROOT = Path(__file__).resolve().parents[1] / 'evidence'
PREFIX = '2026-12-23_'
TRIALS = {
    'independent': (1229, 298, 1526, 69, 69, 319),
    'synchronized': (1349, 216, 1564, 0, 0, 309),
    'synchronized_running': (1611, 4511, 6121, 0, 0, 20),
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def capture(name):
    with (ROOT / 'csv' / (PREFIX + 'telemetry_' + name + '.log')).open(encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        check(next(reader) == ('targetA,actualA,pwm,integral,targetB,actualB,state,pwm_b,'
                               'integral_b,fault_a,fault_b,raw12v,control_count').split(','), name)
        rows = [tuple(map(float, row)) for row in reader]
    running = name.endswith('running')
    for i, row in enumerate(rows):
        check(len(row) == 13 and all(map(isfinite, row)) and row[-1].is_integer(), (name, i))
        check(row[6] == int(not running) and row[9:11] == (0, 0), (name, i, 'state'))
        check(2400 < row[11] <= 4095 if running else 0 <= row[11] < 500, (name, i, 'ADC'))
        if not running:
            check(row[:6] == (0,)*6 and row[7:9] == (0, 0), (name, i, 'CUT'))
    if running:
        steps = [k for k, _ in groupby(rows, lambda r: (r[0], r[4]))]
        check(steps == [(0, 0), (65, 0), (65, 65), (100, 65), (100, 50), (0, 0)], steps)
        check(rows[-1][:6] == (0,)*6 and rows[-1][7:9] == (0, 0), 'final stop')
    ids = [int(r[-1]) for r in rows]
    delta = [y-x for x, y in zip(ids, ids[1:])]
    check(set(delta) <= {0, 1, 2}, 'unexpected counter step')
    same = sum(a[:-1] == b[:-1] for a, b in zip(rows, rows[1:]))
    got = len(ids), ids[0], ids[-1], delta.count(0), delta.count(2), same
    check(got == TRIALS[name], (name, got))
    print('PASS', name, len(ids), 'frames, steps', dict(Counter(delta)), 'same payload', same)
    return ids


def replay(file):
    rows = [json.loads(s) for s in (ROOT / 'uart' / (PREFIX + file + '.jsonl')).read_text(
        encoding='utf-8').splitlines()]
    tx = [v for _, k, v in rows if k == 'TX']
    raw = ''.join(v for _, k, v in rows if k == 'RX')
    lines = [s.removesuffix('\r') for s in raw.split('\n')[1:-1]]
    replies = [s for s in lines if ',' not in s]
    zero = False
    for s in lines:
        if s == 'OK reset':
            zero = True
        if ',' in s:
            f = list(map(float, s.split(',')))
            check(len(f) == 12 and f[6] == 1 and 0 <= f[11] < 500 and
                  all(f[i] == 0 for i in (1, 2, 3, 5, 7, 8, 9, 10)) and
                  (not zero or f[0] == f[4] == 0), s)
    if file.endswith('burst'):
        plan = [part for _, parts in CASES for part in parts]
        check(tx == [p[0] for p in plan] and replies == [s for _, part in plan for s in part], file)
        check(len(lines)-len(replies) == 148 and rows[-1][1:] == ['PASS', dict(
            cases=9, replies=32, telemetry=148)], file)
    else:
        check(tx == ['reset\n', 'help\n', 'txstat reset\n'] + [PACKET]*ROUNDS + ['txstat\n'], file)
        check(replies[:3] == ['OK reset', HELP_REPLY, 'OK txstat reset'], file)
        check(sum(s.startswith('TXSTAT ') for s in replies) == 1 and
              replies[-1].startswith('TXSTAT ') and ',' in lines[-1], file)
        check(validate(lines[lines.index('OK txstat reset'):]) > 0, file)
        check(rows[-1][1:] == ['RESULT', 'PASS'], file)
    print('PASS', file)


def draw(trials):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(11, 6.6))
    fig.subplots_adjust(left=.09, right=.96, top=.79, bottom=.15, hspace=.86)
    fig.text(.09, .92, 'Control counter steps between telemetry frames', fontsize=18,
             color='#153654', weight='bold')
    fig.text(.09, .86, '0   Repeated ID                1   Consecutive IDs                2   One missing ID',
             color='#394f62', fontsize=11)
    titles = ['Independent timers   /   motors off', 'Synchronized   /   motors off',
              'Synchronized   /   motors running']
    for ax, ids, title in zip(axes, trials, titles):
        steps = [y-x for x, y in zip(ids, ids[1:])]
        ax.hlines(1, 2, len(ids), color='#00857b', lw=2)
        for value, color in [(0, '#bc462d'), (2, '#3559ae')]:
            x = [i for i, v in enumerate(steps, 2) if v == value]
            ax.vlines(x, 1, value, color=color, lw=.8)
            ax.scatter(x, [value]*len(x), color=color, s=9)
        ax.set(xlim=(0, 1650), ylim=(-.25, 2.25), yticks=[0, 1, 2])
        ax.spines[:].set_visible(False)
        ax.set_facecolor('#f3f6fa')
        ax.tick_params(length=0, colors='#42576b')
        ax.set_title(title, loc='left', color='#153654')
        ax.set_title(f'{len(ids)} frames    {steps.count(0)} repeated    {steps.count(2)} missing',
                     loc='right', fontsize=10)
    axes[-1].set_xlabel('Frame number within each recording')
    fig.savefig(ROOT / 'plots' / (PREFIX + 'telemetry_sync.png'), dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plot', action='store_true')
    args = parser.parse_args()
    trials = [capture(name) for name in TRIALS]
    for file in ('143709_491404_uart_rx_burst', '143722_315325_uart_tx_pressure',
                 '143834_512041_uart_tx_pressure', '143851_144423_uart_rx_burst'):
        replay(file)
    if args.plot:
        draw(trials)
