"""Replay archived DMA tests offline. No serial port or third-party packages."""
import json
from pathlib import Path

from test_uart_rx_burst import HELP_REPLY, CASES, INVALID_CASES, OVERFLOW_CASES, PREFIX, OVERFLOW
from test_uart_tx_reboot import LOAD, cut, reboot_check
from test_uart_tx_pressure import PACKET, ROUNDS, validate

ROOT = Path(__file__).resolve().parents[1] / 'evidence' / 'uart'
STAT = 'STAT count=245 min=50 max=50 avg=50.00 over50=0 over55=0 over60=0'


def check(condition, message):
    if not condition:
        raise ValueError(message)


def load(name):
    path = ROOT / ('2026-12-22_' + name + '.jsonl')
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    last = -1
    for t, tag, _ in rows:
        check(t >= last and tag not in {'FAIL', 'HOST_LATE', 'SHORT_WINDOW',
                                        'TIMING_WARNING', 'POLL_GAP_MS', 'READ_MS'}, name)
        last = t
    return rows


def decode(rows):
    # Opening the port may split the first telemetry line.
    raw = ''.join(data for _, tag, data in rows if tag == 'RX')
    lines = raw.split('\n')[1:-1]
    lines = [line.removesuffix('\r') for line in lines]
    tx = [data for _, tag, data in rows if tag == 'TX']
    replies = [line for line in lines if ',' not in line]
    zero = False
    for line in lines:
        if line == 'OK reset':
            zero = True
        if ',' in line:
            f = list(map(float, line.split(',')))
            check(len(f) == 12 and f[6] == 1 and 0 <= f[11] < 500 and
                  all(f[i] == 0 for i in (1, 2, 3, 5, 7, 8, 9, 10)) and
                  (not zero or f[0] == f[4] == 0), line)
    return tx, lines, replies


def timing(stamp):
    rows = load(stamp + '_uart_rx_timing')
    tx, lines, replies = decode(rows)
    expected_tx = ['reset\n', 'help\n']
    expected_rx = ['OK reset', HELP_REPLY]
    results = []
    for phase, copies in [('baseline', 0), ('single', 1), ('burst3', 3)]:
        expected_tx += ['stat reset\n'] + (['help\n' * copies] * 120 if copies else []) + ['stat\n']
        expected_rx += ['OK stat reset'] + [HELP_REPLY] * (120 * copies) + [STAT]
        results.append([phase, 120 * copies, STAT])
    check(tx == expected_tx and replies == expected_rx, stamp + ' command sequence')
    check([d for _, k, d in rows if k == 'RESULT'] == results, stamp + ' STAT')
    check(len(lines) - len(replies) == 795 and rows[-1][1:] == ['COMPLETE', 795], stamp)
    print('PASS', stamp, '735 periods, 480 load replies, 795 frames')


def pressure():
    rows = load('221754_358981_uart_tx_pressure')
    tx, lines, replies = decode(rows)
    check(tx == ['reset\n', 'help\n', 'txstat reset\n'] + [PACKET] * ROUNDS + ['txstat\n'], 'TX')
    check(replies[:3] == ['OK reset', HELP_REPLY, 'OK txstat reset'], 'setup')
    check(replies[-1] == 'TXSTAT ok=342 full=0 format=0 drop=26' and
          sum(line.startswith('TXSTAT ') for line in replies) == 1, 'TXSTAT')
    check(validate(lines[lines.index('OK txstat reset'):]) == 26, 'drop')
    check(',' in lines[-1] and rows[-1][1:] == ['RESULT', 'PASS'], 'recovery')
    print('PASS pressure')



def regression(stamp, suite, cases, count, frames):
    rows = load(stamp + '_uart_rx_' + suite)
    tx, lines, replies = decode(rows)
    sends, expected = [], []
    for _, parts in cases:
        for data, answer in parts:
            sends.append(data)
            expected.extend(PREFIX[:46] + [OVERFLOW] if answer is None else answer)
    check(tx == sends and replies == expected and len(replies) == count, suite)
    check(len(lines) - count == frames, suite + ' telemetry')
    check(rows[-1][1:] == ['PASS', dict(cases=len(cases), replies=count, telemetry=frames)], suite)
    print('PASS', suite, len(cases), 'cases,', count, 'replies,', frames, 'frames')


def reboot():
    rows = load('224406_974756_uart_tx_reboot')
    check([v for _, k, v in rows if k == 'TX'] == ['reset\n', LOAD, 'reset\n'], 'reboot TX')
    raw = ''.join(v for _, k, v in rows if k == 'RX')
    lines = raw.split('\n')[1:-1]
    check([s for s in lines if ',' not in s] ==
          ['OK reset\r'] + [HELP_REPLY + '\r'] * 12 + ['reboot\r', 'OK reset\r'], 'reply order/CRLF')
    first = lines.index('OK reset\r')
    last = lines.index('OK reset\r', first + 1)
    for line in lines[:first]:
        cut(line)
    startup = reboot_check([s.removesuffix('\r') for s in lines[first+1:last]])
    check([v for _, k, v in rows if k == 'FIRST_FRAME'] == [startup], 'startup marker')
    check(startup == '65.0,0.0,1329,65,65.0,0.0,0,1329,65,0,0,14', 'archived first frame')
    check(len(lines[last+1:]) >= 5 and rows[-1][1:] == ['PASS', 'reboot under load'], 'final reset')
    for line in lines[last+1:]:
        cut(line, 0)
    print('PASS reboot delivery, known first-frame state=0, final targets zero')


if __name__ == '__main__':
    for stamp in ('213644_769101', '213934_862932', '214024_195685'):
        timing(stamp)
    pressure()
    regression('223741_541712', 'burst', CASES, 32, 147)
    regression('223754_625265', 'invalid', INVALID_CASES, 20, 185)
    regression('223809_538075', 'overflow', OVERFLOW_CASES, 100, 123)
    reboot()
