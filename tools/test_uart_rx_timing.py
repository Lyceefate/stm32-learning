"""Experiment 06. Run with motor VM disconnected, next to test_uart_rx_burst.py."""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path
from test_uart_rx_burst import Port, HELP_REPLY

STAT = re.compile(r'STAT count=(\d+) min=(\d+) max=(\d+) avg=(\d+\.\d{2}) over50=(\d+) over55=(\d+) over60=(\d+)')


class HostTimingError(RuntimeError):
    """The PC missed a load slot. Do not use this run for comparison."""


def run(port, log):
    buf = bytearray()
    frames = 0
    synced = zero = False
    last = time.perf_counter()
    replies = []

    def collect(deadline):
        nonlocal frames, synced, last
        while time.perf_counter() < deadline:
            chunk = port.read()
            if time.perf_counter() - last > 0.6:
                raise RuntimeError('No recent telemetry')
            if not chunk:
                time.sleep(.002)
                continue
            log('RX', chunk.decode('latin1'))
            buf.extend(chunk)
            while b'\n' in buf:
                line, _, tail = buf.partition(b'\n')
                buf[:] = tail
                if not synced:
                    synced = True
                    continue
                line = line.removesuffix(b'\r').decode('ascii')
                if ',' not in line:
                    replies.append(line)
                    continue
                f = list(map(float, line.split(',')))
                if (len(f) != 12 or f[6] != 1 or not 0 <= f[11] < 500
                        or any(f[i] != 0 for i in (1, 2, 3, 5, 7, 8, 9, 10))
                        or (zero and (f[0] != 0 or f[4] != 0))):
                    raise RuntimeError('Check CUT / telemetry: ' + line)
                last = time.perf_counter()
                frames += 1

    def send(s):
        port.write(s.encode('ascii'))
        log('TX', s)

    def check(expected):
        if replies != expected:
            raise RuntimeError(f'{len(replies)} replies, expected {len(expected)}; see raw log')
        replies.clear()

    collect(time.perf_counter()+1)
    if frames < 5 or replies:
        raise RuntimeError('Bad preflight')
    send('reset\n')
    collect(time.perf_counter()+.35)
    check(['OK reset'])
    zero = True
    send('help\n')
    collect(time.perf_counter()+.35)
    check([HELP_REPLY])
    print('CUT and firmware help checked')
    for name, copies in [('baseline', 0), ('single', 1), ('burst3', 3)]:
        print('Running', name, flush=True)
        log('PHASE', name)
        send('stat reset\n')
        start = time.perf_counter()
        collect(start+.25)
        check(['OK stat reset'])
        for k in range(120):
            due = start + .25 + k*.1
            deadline = due + .1

            def guard(stage, target):
                # Reject a disrupted run instead of compressing the load or
                # attributing an expired receive window to the firmware.
                late = time.perf_counter() - target
                if late > .025:
                    raise HostTimingError(
                        f'{name} slot {k+1}/120 {stage} late by {late*1000:.1f} ms '
                        '(limit 25 ms). Rerun; no catch-up writes.')

            guard('start', due)
            if copies:
                send('help\n'*copies)
                guard('write/log', due)
            collect(deadline)
            guard('collect', deadline)
            if len(replies) != copies:
                raise RuntimeError(f'{name} slot {k+1}/120: {len(replies)} replies, '
                                   f'expected {copies}, partial bytes={len(buf)}')
            check([HELP_REPLY]*copies)
        send('stat\n')
        collect(time.perf_counter()+.45)
        match = STAT.fullmatch(replies[0]) if len(replies)==1 else None
        if not match:
            raise RuntimeError('Bad STAT response: '+repr(replies))
        n, lo, hi, avg, a, b, d = match.groups()
        if not (0 <= int(d) <= int(b) <= int(a) <= int(n) and
                int(n)>0 and 50 <= int(lo) <= float(avg) <= int(hi)):
            raise RuntimeError('Inconsistent STAT')
        log('RESULT', [name, copies*120, replies[0]])
        print(name, replies.pop())
    return frames


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port', required=True, type=str.upper)
    args = cli.parse_args()
    if not re.fullmatch(r'COM[1-9][0-9]*', args.port):
        cli.error('Use COM7 or another COM number')
    now = datetime.now().astimezone()
    path = Path('evidence/uart') / now.strftime('%Y-%m-%d_%H%M%S_%f_uart_rx_timing.jsonl')
    path.parent.mkdir(parents=True, exist_ok=True)
    print('Log:', path.resolve())
    start = time.perf_counter()
    with path.open('x', encoding='utf-8') as fp:
        def log(event, data):
            fp.write(json.dumps([round(time.perf_counter()-start, 6), event, data])+'\n')
            fp.flush()
        log('BEGIN', [now.isoformat(), args.port, '115200 8N1', 'host elapsed seconds'])
        try:
            port = Port(args.port)
            try:
                frames = run(port, log)
            finally:
                port.close()
        except HostTimingError as e:
            log('HOST_LATE', str(e))
            print('INVALID HOST_LATE:', e)
            return 2
        except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
            log('FAIL', repr(e))
            print('FAIL', e)
            return 1
        log('COMPLETE', frames)
        print('COMPLETE: 3 timing windows, telemetry frames:', frames)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
