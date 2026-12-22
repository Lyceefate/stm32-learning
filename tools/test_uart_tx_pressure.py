"""Windows, Python 3.9+. Disconnect 12 V motor power and close serial viewers.
Run from project root: python -B tools/test_uart_tx_pressure.py --port COM7
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import time

from test_uart_rx_burst import Port, HELP_REPLY

TXSTAT = re.compile(r'TXSTAT ok=(\d+) full=(\d+) format=(\d+) drop=(\d+)')
PACKET = ('help\n' * 8 + 'q01\n' + 'help\n' * 7 + 'q02\n' + 'help\n' * 7 + 'q03\n')
EXPECTED = ([HELP_REPLY] * 8 + ['ERR: q01'] + [HELP_REPLY] * 7 +
            ['ERR: q02'] + [HELP_REPLY] * 7 + ['ERR: q03'])
ROUNDS = 10


def validate(lines):
    if not lines or lines[0] != 'OK txstat reset':
        raise ValueError('Missing reset reply')
    frames = 0
    replies = []
    for line in lines[1:]:
        if line.startswith('TXSTAT '):
            break
        if ',' in line:
            frames += 1
        else:
            replies.append(line)
    else:
        raise ValueError('Missing TXSTAT')
    expected = EXPECTED * ROUNDS
    if replies != expected:
        idx = next((i for i, pair in enumerate(zip(replies, expected))
                    if pair[0] != pair[1]), min(len(replies), len(expected)))
        raise ValueError(f'Reply #{idx+1}: got {replies[idx:idx+1]}, expected {expected[idx:idx+1]}')
    match = TXSTAT.fullmatch(line)
    if not match:
        raise ValueError('Malformed ' + line)
    ok, full, fmt, drop = map(int, match.groups())
    if full or fmt or ok != 1 + len(expected) + frames:
        raise ValueError(f'Expected ok={1+len(expected)+frames}, full=format=0; got {line}')
    print(f'{len(replies)} ordered replies, {frames} telemetry frames between markers')
    print(line)
    return drop


def run(port, log):
    buf = bytearray()
    synced = False
    frames = 0
    zero = False
    lines = []

    def collect(seconds):
        nonlocal synced, frames
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            chunk = port.read()
            if not chunk:
                time.sleep(.002)
                continue
            log('RX', chunk.decode('latin1'))
            buf.extend(chunk)
            while b'\n' in buf:
                raw, _, tail = buf.partition(b'\n')
                buf[:] = tail
                if not synced:
                    synced = True
                    continue
                line = raw.removesuffix(b'\r').decode('ascii')
                if ',' in line:
                    f = list(map(float, line.split(',')))
                    if (len(f) != 12 or f[6] != 1 or not 0 <= f[11] < 500
                            or any(f[i] != 0 for i in (1, 2, 3, 5, 7, 8, 9, 10))
                            or (zero and (f[0] != 0 or f[4] != 0))):
                        raise ValueError('Check CUT / telemetry: ' + line)
                    frames += 1
                lines.append(line)

    def exchange(data, expected, seconds):
        start = len(lines)
        before = frames
        port.write(data.encode('ascii'))
        log('TX', data)
        collect(seconds)
        actual = [s for s in lines[start:] if ',' not in s]
        if actual != expected or frames == before:
            raise ValueError(f'Expected {len(expected)} replies and telemetry, got {actual!r}, frames={frames-before}')

    collect(1)
    if frames < 5 or len(lines) != frames:
        raise ValueError('Preflight failed')
    exchange('reset\n', ['OK reset'], .4)
    zero = True
    exchange('help\n', [HELP_REPLY], .35)
    print('CUT, zero targets and help checked')
    exchange('txstat reset\n', ['OK txstat reset'], .3)
    marker = lines.index('OK txstat reset')
    for i in range(ROUNDS):
        exchange(PACKET, EXPECTED, .55)
        print(f'PASS burst {i+1}/{ROUNDS}')
    port.write(b'txstat\n')
    log('TX', 'txstat\n')
    collect(.5)
    stats = [i for i, s in enumerate(lines) if s.startswith('TXSTAT ')]
    if len(stats) != 1 or not lines[stats[0]+1:] or any(',' not in s for s in lines[stats[0]+1:]):
        raise ValueError('Missing TXSTAT, extra reply or no subsequent telemetry')
    return validate(lines[marker:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, type=str.upper)
    args = parser.parse_args()
    if not re.fullmatch(r'COM[1-9][0-9]*', args.port):
        parser.error('Expected COM number')
    path = Path('evidence/uart') / datetime.now().strftime('%Y-%m-%d_%H%M%S_%f_uart_tx_pressure.jsonl')
    path.parent.mkdir(parents=True, exist_ok=True)
    print('Log:', path.resolve())
    events = []
    start = time.perf_counter()

    def log(kind, data):
        events.append([round(time.perf_counter()-start, 6), kind, data])

    port = None
    try:
        port = Port(args.port)
        drop = run(port, log)
        result = 'PASS' if drop else 'INCONCLUSIVE: telemetry drop not observed'
        log('RESULT', result)
        print(result)
        return 0 if drop else 2
    except Exception as exc:
        log('FAIL', str(exc))
        print('FAIL', exc)
        return 1
    finally:
        if port is not None:
            port.close()
        path.write_text(''.join(json.dumps(e)+'\n' for e in events), encoding='utf-8')


if __name__ == '__main__':
    raise SystemExit(main())
