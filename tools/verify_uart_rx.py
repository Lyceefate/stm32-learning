"""Read-only checks for the six archived 2026-12-20 captures. No board required."""
import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from statistics import mean

TAG = '2026-12-20_uart_rx_'
# Original screenshot documents. Normalize Git line endings only for SVG.
PLOTS = {'basic_commands.svg': '2f0203d49c220d8db21cb2505e116fa5eaf424fe9c11cda7c0c9dcea578ee437',
 'basic_target_hold.png': 'a2fd8b2e57916767edcf86d8acacafaa71bc37fcee627fd3788b457207fdadd2',
 'speed.png': 'bb65a4f4cef5268ecd00d326a7872acd40a7e968a17f3f3df0eab144e1e3f9fd',
 'speed_commands.svg': '320e99a6ff389dba575c1a7d5638db5f0507ce1afd5861367a70e3df2e4c41be',
 'timing.png': '764c65948c082a1658e7278f360e59a97e78494b7d766e2a47b2c38ee99ab113'}

# Freeze wire expectations here so later firmware and test changes cannot
# silently redefine what the archived board should have replied.
PROBE = 'rx_' + '0123456789012345678901234567'
assert len(PROBE) == 31
CASES = [
    ('reset', [('reset\n', ['OK reset'])]),
    ('burst', [('speed 0\nspeedb 0\nreseta\nresetb\n',
                ['OK speed=0.0', 'OK speedb=0.0', 'OK reseta', 'OK resetb'])]),
    ('fragment', [('spe', []), ('edb 0', []), ('\n', ['OK speedb=0.0'])]),
    ('endings', [('reseta\rresetb\nreset\r\n', ['OK reseta', 'OK resetb', 'OK reset'])]),
    ('blank', [('\r\n\n\r\r\n', [])]),
    ('split_crlf', [('speed 0\r', ['OK speed=0.0']), ('\n', [])]),
    ('31_bytes', [(PROBE + '\n', ['ERR: ' + PROBE])]),
    ('ordered', [(''.join(f'q{i:02}\n' for i in range(20)),
                  [f'ERR: q{i:02}' for i in range(20)])]),
    ('final', [('reset\n', ['OK reset'])]),
]


# Experiment 04. All lengths exclude line terminators. No nonzero speed requests.
VALID31 = 'speed ' + ' ' * 24 + '0'
assert len(VALID31) == 31
LONG = 'ERR line too long'
BAD = 'ERR invalid byte'
A0, B0 = 'OK speed=0.0', 'OK speedb=0.0'
INVALID_CASES = [
    ('reset', [('reset\n', ['OK reset'])]),
    ('valid31', [(VALID31 + '\r\n', [A0])]),
    ('reject32', [(VALID31 + 'x\r\nspeedb 0\n', [LONG, B0])]),
    ('long_suffix', [('x' * 32 + 'reset\nspeed 0\n', [LONG, A0])]),
    ('split_long', [('x' * 31, []), ('x' * 33, []), ('\r', [LONG]), ('\n', [])]),
    ('nul_start', [('\x00reset\nspeed 0\n', [BAD, A0])]),
    ('nul_middle', [('speed 0\x00abc\r\nspeedb 0\n', [BAD, B0])]),
    ('nul_end', [('speedb 0\x00\nspeed 0\n', [BAD, A0])]),
    ('split_nul', [('speed 0', []), ('\x00', []), ('abc\nresetb\n', [BAD, 'OK resetb'])]),
    ('multiple_nul', [('\x00\x00\r\nspeed 0\n', [BAD, A0])]),
    ('long_and_nul', [('x' * 15 + '\x00' + 'x' * 16 + '\nspeedb 0\n', [LONG, B0])]),
    ('final', [('reset\n', ['OK reset'])]),
]
OLD_HELP = ('cmds: speed <0 or 1-200> | speedb <0 or 1-200> | '
            'reseta | resetb | reset | reboot | led on | led off | help')
NEW_HELP = OLD_HELP.replace('off | help', 'off | stat | stat reset | help')
FLOOD = [OLD_HELP]*4 + [f'ERR: q{i:02}' for i in range(29)] + ['ERR rx overflow']
BURST = 'help\n'*4 + ''.join(f'q{i:02}\n' for i in range(56))
OVERFLOW_CASES = [
    ('reset', [('reset\n', ['OK reset'])]),
    ('flood_lf', [(BURST, FLOOD)]),
    ('resume_first', [('speed 0\nresetb\n', [A0, 'OK resetb'])]),
    ('flood_partial', [(BURST+'spe', FLOOD)]),
    ('discard_tail', [('ed 0\n', [])]),
    ('resume_next', [('speedb 0\nreseta\n', [B0, 'OK reseta'])]),
    ('final', [('reset\n', ['OK reset'])]),
]
BASE = 'STAT count=245 min=50 max=50 avg=50.00 over50=0 over55=0 over60=0'
HIGH = 'STAT count=231 min=50 max=87 avg=53.11 over50=59 over55=29 over60=15'
PHASES = [('baseline', 0, BASE), ('single', 1, BASE), ('burst3', 3, HIGH)]


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def speed(root):
    def rows(ext, header):
        path = root / 'csv' / (TAG + 'speed.' + ext)
        with path.open(encoding='utf-8-sig', newline='') as f:
            it = csv.reader(f, strict=True)
            check(next(it, []) == header.split(','), path.name + ' header')
            data = [tuple(map(float, row)) for row in it]
        check(len(data) == 4092, path.name + ' frame count')
        return data

    raw = rows('log', 'targetA,actualA,pwm,integral,targetB,actualB,state,pwm_b,integral_b,fault_a,fault_b,raw12v')
    data = rows('csv', 't_ms,target,actual,pwm,integral,target_b,actual_b,state,pwm_b,integral_b,fault_a,fault_b,raw12v')
    changes = []
    for i, (r, d) in enumerate(zip(raw, data)):
        loc = f'speed row {i+2}'
        check(len(r) == 12 and all(map(math.isfinite, r)) and d == (50*i, *r), loc+' LOG/CSV mismatch')
        t, ta, va, pa, ia, tb, vb, state, pb, ib, fa, fb, vm = d
        check(state == fa == fb == 0 and 2576 <= vm <= 2655, loc+' power/fault')
        if not changes or changes[-1][1:] != (ta, tb):
            changes.append((t, ta, tb))
        if 67700 <= t < 139850:
            check(min(pa, ia, pb, ib) > 0, loc+' unexpected zero')
        if not ta:
            check((pa, ia) == ((852, 1915) if t == 194350 else (0, 0)), loc+' stop A')
        if not tb:
            check(pb == ib == 0, loc+' stop B')
    check(changes == [(0,0,0),(3550,65.5,0),(12500,65.5,65.5),(42800,87.7,65.5),
                      (67700,87.7,50.3),(139850,66,50.3),(169200,66,65.5),
                      (194350,0,65.5),(200800,0,0)], 'target changes')
    for end, expected in [(139850,(87.700,50.210)), (194350,(65.989,65.514))]:
        window = data[end//50-100:end//50]
        check(tuple(round(mean(d[j] for d in window), 3) for j in (2,6)) == expected, 'steady speed')
    print('02 PASS 4092 x 12, 9 target segments, steady means, stops')


def wire(path, frames, timing=False):
    events = [json.loads(x) for x in path.read_text(encoding='utf-8-sig').splitlines()]
    check(events[0][1] == 'BEGIN' and events[-1][1] == ('COMPLETE' if timing else 'PASS'), path.name)
    expected, prefixes = [], []
    pending, last, n = '', -1, 0
    tx, answers, checks, results = [], [], [], []
    for t, event, value in events:
        check(t >= last and event != 'FAIL', f'{path.name} event at {t}')
        last = t
        if event == 'TX':
            tx.append((t, value))
            answers.append([])
        elif event == 'EXPECT':
            expected.append(value)
        elif event == 'PREFIX':
            prefixes.append(value)
        elif event == 'CHECK':
            checks.append((value['case'], value['got']))
        elif event == 'RESULT':
            results.append(tuple(value))
        elif event == 'RX':
            pending += value
            while '\n' in pending:
                line, pending = pending.split('\n', 1)
                if ',' not in line:
                    check(answers and line.endswith('\r'), f'{path.name} malformed reply {line!r}')
                    answers[-1].append(line[:-1])
                    continue
                nums = list(map(float, line.split(',')))
                check(len(nums) == 12 and nums[6] == 1 and 0 <= nums[11] < 500
                      and all(nums[i] == 0 for i in (1,2,3,5,7,8,9,10)), f'CUT at {t}')
                if not timing or len(tx) >= 2:
                    check(nums[0] == nums[4] == 0, f'nonzero target at {t}')
                n += 1
    # All four files start on a complete line, which live capture skips for sync.
    check(not pending and n == frames+1, f'{path.name} telemetry or trailing bytes: {n}')
    if not timing:
        labels = [label for label, lines in checks if lines == FLOOD]
        check(prefixes == [dict(case=label, complete=33, numbered=29) for label in labels], 'PREFIX mismatch')
        check(expected == [('ordered prefix then one ERR rx overflow' if lines == FLOOD else lines)
                           for lines in answers], path.name+' EXPECT/RX mismatch')
    return tx, answers, checks, results, events[-1][2]


def serial(root):
    def read(name, frames, timing=False):
        return wire(root/'uart'/('2026-12-20_'+name+'.jsonl'), frames, timing)

    for number, name, cases, frames in [
        (3,'105555_598498_uart_rx_burst',CASES,147),
        (4,'105805_265083_uart_rx_invalid',INVALID_CASES,185),
        (5,'110009_457165_uart_rx_overflow',OVERFLOW_CASES,124)]:
        tx, got, checks, _, final = read(name, frames)
        plan = [(label, data, replies) for label, parts in cases for data, replies in parts]
        check(len(tx) == len(checks) == len(plan), name+' write count')
        for i, (label, data, replies) in enumerate(plan):
            check(tx[i][1] == data and got[i] == replies and checks[i] == (label,replies),
                  f'{name} write {i+1} {label}: {got[i]!r}')
        total = sum(map(len, got))
        check(final == dict(cases=len(cases), replies=total, telemetry=frames), name+' summary')
        print(f'0{number} PASS {len(cases)} cases, {total} replies, {frames} synced frames')

    tx, got, _, results, end = read('150517_510181_uart_rx_timing',787,True)
    plan = [('reset\n',['OK reset']), ('help\n',[NEW_HELP])]
    for phase, copies, result in PHASES:
        start = len(plan)
        plan.append(('stat reset\n',['OK stat reset']))
        if copies:
            plan.extend([('help\n'*copies,[NEW_HELP]*copies)]*120)
        plan.append(('stat\n',[result]))
        check(len(tx) >= len(plan) and abs(tx[len(plan)-1][0]-tx[start][0]-12.25)<.03, phase+' duration')
    check([(s, lines) for (_,s),lines in zip(tx,got)] == plan, '06 raw TX/RX sequence')
    check(results == [(name,k*120,s) for name,k,s in PHASES] and end == 787, '06 stats')
    print('06 PASS 480 load replies, 3 STAT windows; burst3 max=87 ms, >50 ms=59/231')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args().root / 'evidence'
    for suffix, digest in PLOTS.items():
        path = root/'plots'/(TAG+suffix)
        data = path.read_bytes()
        if suffix.endswith('.svg'):
            data = data.replace(b'\r\n',b'\n')
        check(hashlib.sha256(data).hexdigest() == digest, path.name+' changed')
    print('01 SHA256 OK: 5 visual files (screenshot contents reviewed manually)')
    speed(root)
    serial(root)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, csv.Error) as exc:
        sys.exit(f'FAIL: {exc}')
