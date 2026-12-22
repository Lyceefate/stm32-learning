"""Run from project root with motor 12 V physically disconnected throughout.
python -B tools/test_uart_tx_reboot.py --port COM7
Requires test_uart_rx_burst.py alongside this file. Windows Python 3.9+.
"""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from test_uart_rx_burst import Port, HELP_REPLY

LOAD = 'help\n' * 12 + 'reboot\nqafter\n'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def frame(line):
    v = list(map(float, line.split(',')))
    require(len(v) == 12 and 0 <= v[11] < 500 and
            all(v[i] == 0 for i in (1, 5, 9, 10)), 'Check CUT and axes: ' + line)
    return v


def cut(line, target=None):
    v = frame(line)
    require(v[6] == 1 and all(v[i] == 0 for i in (2, 3, 7, 8)), 'Expected CUT: ' + line)
    if target is not None:
        require(v[0] == v[4] == target, 'Unexpected targets: ' + line)


def reboot_check(lines):
    replies = [s for s in lines if ',' not in s]
    require(replies == [HELP_REPLY] * 12 + ['reboot'], 'Unexpected replies: ' + repr(replies))
    index = lines.index('reboot')
    for line in lines[:index]:
        if ',' in line:
            cut(line, 0)
    startup = lines[index+1:]
    require(len(startup) >= 6, 'Missing startup telemetry')
    first = frame(startup[0])
    require(first[0] == first[4] == 65 and first[6] in (0, 1), 'Unexpected first frame')
    if first[6] == 1:
        cut(startup[0], 65)
    for line in startup[1:]:
        cut(line, 65)
    return startup[0]


def run(port, log):
    pending = bytearray()
    synced = False

    def collect(seconds):
        nonlocal synced
        lines = []
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline:
            chunk = port.read()
            if not chunk:
                time.sleep(.002)
                continue
            log('RX', chunk.decode('latin1'))
            pending.extend(chunk)
            while b'\n' in pending:
                raw, _, tail = pending.partition(b'\n')
                pending[:] = tail
                if synced:
                    lines.append(raw.removesuffix(b'\r').decode('ascii'))
                synced = True
        return lines

    def send(data):
        port.write(data.encode('ascii'))
        log('TX', data)

    def reset():
        send('reset\n')
        lines = collect(.65)
        require([s for s in lines if ',' not in s] == ['OK reset'], 'Bad reset reply')
        idx = lines.index('OK reset')
        require(len(lines) >= idx + 6, 'Missing reset telemetry')
        for i, s in enumerate(lines):
            if i != idx:
                cut(s, 0 if i > idx else None)

    lines = collect(1)
    require(len(lines) >= 5, 'No recent telemetry')
    for line in lines:
        cut(line)
    reset()
    print('PASS preflight CUT and zero targets')
    try:
        send(LOAD)
        lines = collect(2.5)
        first = reboot_check(lines)
        log('FIRST_FRAME', first)
        print('First startup frame:', first)
        print('PASS 12 help replies then reboot, no qafter reply, targets 65/65')
        if frame(first)[6] == 0:
            print('NOTE first frame not CUT; subsequent frames CUT')
    finally:
        reset()
        print('PASS reset and zero targets confirmed')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port', required=True, type=str.upper)
    args = cli.parse_args()
    if not re.fullmatch(r'COM[1-9][0-9]*', args.port):
        cli.error('Expected COM number')
    path = Path('evidence/uart') / datetime.now().strftime('%Y-%m-%d_%H%M%S_%f_uart_tx_reboot.jsonl')
    path.parent.mkdir(parents=True, exist_ok=True)
    print('Log:', path.resolve())
    start = time.perf_counter()
    events = []

    def log(tag, value):
        events.append([round(time.perf_counter() - start, 6), tag, value])

    try:
        port = Port(args.port)
        try:
            run(port, log)
        finally:
            port.close()
    except (Exception, KeyboardInterrupt) as exc:
        log('FAIL', repr(exc))
        print('FAIL', repr(exc), 'Keep 12 V disconnected and confirm zero targets manually.')
        return 1
    else:
        log('PASS', 'reboot under load')
        print('PASS reboot under load')
        return 0
    finally:
        path.write_text(''.join(json.dumps(row)+'\n' for row in events), encoding='utf-8')


if __name__ == '__main__':
    raise SystemExit(main())
