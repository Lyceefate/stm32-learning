"""STM32F407 UART RX experiments 03 to 05. Windows Python 3.9+, no external packages.
Disconnect motor VM, close SerialPlot and keep the MCU powered. Run from project root:
python tools/test_uart_rx_burst.py --port COM7 [--invalid | --overflow]
"""
import argparse
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
import json
from pathlib import Path
import re
import time


class Port:
    """Synchronous Win32 COM, 115200 8N1, no flow control or DTR/RTS assertion."""
    def __init__(self, name):
        api = c.WinDLL('kernel32', use_last_error=True)
        def bind(name, restype, *args):
            f = getattr(api, name)
            f.restype, f.argtypes = restype, args
            return f
        H, D, P = w.HANDLE, w.DWORD, c.c_void_p
        op = bind('CreateFileW', H, w.LPCWSTR, D, D, P, D, D, H)
        self.close_handle = bind('CloseHandle', w.BOOL, H)
        self.read_file = bind('ReadFile', w.BOOL, H, P, D, P, P)
        self.write_file = bind('WriteFile', w.BOOL, H, P, D, P, P)
        self.h = op('\\\\.\\' + name, 0xC0000000, 0, None, 3, 0, None)
        if self.h == H(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            class DCB(c.Structure):
                _fields_ = [('size', D), ('baud', D), ('flags', D),
                            ('reserved', w.WORD), ('xon', w.WORD), ('xoff', w.WORD),
                            ('bits', c.c_ubyte), ('parity', c.c_ubyte),
                            ('stop', c.c_ubyte), ('chars', c.c_char * 5),
                            ('reserved1', w.WORD)]
            cfg = DCB()
            cfg.size = c.sizeof(cfg)
            self.check(bind('GetCommState', w.BOOL, H, P)(self.h, c.byref(cfg)))
            cfg.baud, cfg.flags, cfg.bits, cfg.parity, cfg.stop = 115200, 1, 8, 0, 0
            self.check(bind('SetCommState', w.BOOL, H, P)(self.h, c.byref(cfg)))
            timeout = (D * 5)(0xffffffff, 0, 0, 0, 1000)
            self.check(bind('SetCommTimeouts', w.BOOL, H, P)(self.h, timeout))
        except BaseException:
            self.close()
            raise

    @staticmethod
    def check(ok):
        if not ok:
            raise c.WinError(c.get_last_error())

    def read(self):
        data, n = c.create_string_buffer(4096), w.DWORD()
        self.check(self.read_file(self.h, data, len(data), c.byref(n), None))
        return data.raw[:n.value]

    def write(self, data):
        n = w.DWORD()
        self.check(self.write_file(self.h, data, len(data), c.byref(n), None))
        if n.value != len(data):
            raise RuntimeError('Short write')

    def close(self):
        self.close_handle(self.h)


# Each tuple contains one host write and the ordered replies due before the next write.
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


# Experiment 05: short lines only. Four long replies slow down the consumer.
# A 127-byte queue admits at least four help lines and 26 numbered probes.
HELP_REPLY = ('cmds: speed <0 or 1-200> | speedb <0 or 1-200> | '
              'reseta | resetb | reset | reboot | led on | led off | stat | stat reset | help')
PROBES = [f'q{i:02}' for i in range(56)]
BURST = 'help\n' * 4 + ''.join(q + '\n' for q in PROBES)
PREFIX = [HELP_REPLY] * 4 + ['ERR: ' + q for q in PROBES]
OVERFLOW = 'ERR rx overflow'
OVERFLOW_CASES = [
    ('reset', [('reset\n', ['OK reset'])]),
    ('flood_lf', [(BURST, None)]),
    ('resume_first', [('speed 0\nresetb\n', [A0, 'OK resetb'])]),
    ('flood_partial', [(BURST + 'spe', None)]),
    # If "spe" is not discarded or the suffix is accepted, an extra reply appears.
    ('discard_tail', [('ed 0\n', [])]),
    ('resume_next', [('speedb 0\nreseta\n', [B0, 'OK reseta'])]),
    ('final', [('reset\n', ['OK reset'])]),
]


def verify_flood(lines):
    if OVERFLOW not in lines:
        raise RuntimeError('No ERR rx overflow observed; overflow recovery unverified')
    if lines[-1] != OVERFLOW or lines.count(OVERFLOW) != 1:
        raise RuntimeError('Expected exactly one overflow reply after draining')
    n = len(lines) - 1
    if not 30 <= n <= len(PREFIX) or lines[:-1] != PREFIX[:n]:
        raise RuntimeError(f'Unexpected reply prefix ({n} replies), check raw RX log')
    return n


def run(port, log, cases=CASES):
    buf = bytearray()
    frames = 0
    total = 0
    synced = False

    def collect(seconds, require_zero):
        nonlocal frames, synced
        replies = []
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            chunk = port.read()
            if not chunk:
                time.sleep(.003)
                continue
            log('RX', chunk.decode('latin1'))
            buf.extend(chunk)
            while b'\n' in buf:
                raw, _, tail = buf.partition(b'\n')
                buf[:] = tail
                if not synced:  # Opening COM may cut the first line in half.
                    synced = True
                    continue
                line = raw.removesuffix(b'\r').decode('ascii')
                fields = line.split(',')
                if len(fields) != 12:
                    replies.append(line)
                    continue
                nums = list(map(float, fields))
                if (nums[6] != 1 or not 0 <= nums[11] < 500 or
                        any(nums[i] != 0 for i in (1, 2, 3, 5, 7, 8, 9, 10))):
                    raise RuntimeError('Expected CUT, stationary axes and no faults: ' + line)
                if require_zero and (nums[0] != 0 or nums[4] != 0):
                    raise RuntimeError('Unexpected target: ' + line)
                frames += 1
            if len(buf) > 4096:
                raise RuntimeError('Missing LF')
        return replies

    extra = collect(1.0, False)
    if frames < 5 or extra:
        raise RuntimeError(f'Preflight failed: {frames} telemetry lines, extra={extra!r}')
    print('CUT confirmed. Starting command checks.')
    for name, parts in cases:
        for data, expected in parts:
            before = frames
            log('EXPECT', expected if expected is not None else 'ordered prefix then one ERR rx overflow')
            port.write(data.encode('ascii'))
            log('TX', data)
            wait = 1.2 if expected is None else (.85 if len(expected) > 5 else .45)
            got = collect(wait, name != 'reset')
            log('CHECK', dict(case=name, got=got, frames=frames-before))
            if expected is None:
                n = verify_flood(got)
                print(f'  {len(data)} bytes, {n} ordered replies before overflow')
                log('PREFIX', dict(case=name, complete=n, numbered=n-4))
            if frames == before or (expected is not None and got != expected):
                raise RuntimeError(f'{name}: expected {expected!r}, got {got!r}, frames={frames-before}')
            total += len(got)
        print('PASS', name)
    before = frames
    if collect(.6, True) or frames - before < 3:
        raise RuntimeError('Late reply or missing final telemetry')
    return dict(cases=len(cases), replies=total, telemetry=frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, type=str.upper)
    parser.add_argument('--out', type=Path, default=Path('evidence/uart'))
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--invalid', action='store_true', help='Run experiment 04 instead of 03')
    group.add_argument('--overflow', action='store_true', help='Run experiment 05 instead of 03')
    args = parser.parse_args()
    cases = INVALID_CASES if args.invalid else CASES
    suite = 'invalid' if args.invalid else 'burst'
    if args.overflow:
        cases, suite = OVERFLOW_CASES, 'overflow'
    if not re.fullmatch(r'COM[1-9][0-9]*', args.port):
        parser.error('Use a COM port such as COM7')
    args.out.mkdir(parents=True, exist_ok=True)
    now = datetime.now().astimezone()
    path = args.out / (now.strftime('%Y-%m-%d_%H%M%S_%f') + f'_uart_rx_{suite}.jsonl')
    print('Log:', path.resolve())
    with path.open('x', encoding='utf-8') as fp:
        start = time.monotonic()
        def log(event, data):
            fp.write(json.dumps([round(time.monotonic()-start, 6), event, data]) + '\n')
            fp.flush()
        log('BEGIN', [now.isoformat(), args.port, '115200 8N1', 'host elapsed seconds'])
        try:
            port = Port(args.port)
            try:
                result = run(port, log, cases)
            finally:
                port.close()
        except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as exc:
            log('FAIL', repr(exc))
            print('FAIL', exc)
            return 1
        log('PASS', result)
        print('PASS', result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())


