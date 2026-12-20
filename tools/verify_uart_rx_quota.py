"""Read-only replay of the archived UART quota trials, Python 3.9+."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
root = parser.parse_args().root
sys.path.insert(0, str(root / 'tools'))
from verify_uart_rx import check, CASES, INVALID_CASES, OVERFLOW_CASES, NEW_HELP, BASE

# Capture ID, synced telemetry, single-window deviations, burst3 counters, HTHH, HHTH
runs = [
    ('150517_510181',787,False,(231,87,'53.11',59,29,15),0,0),
    ('164303_826888',790,True, (232,90,'52.91',58,28,14),0,0),
    ('164510_181159',788,False,(235,65,'52.22',81,43,11),12,14),
    ('165300_175662',790,True, (235,65,'52.22',81,44,13),10,12),
    ('165419_942118',789,False,(234,65,'52.24',81,47,12),10,12),
]
flood = [NEW_HELP]*4 + [f'ERR: q{i:02}' for i in range(28)] + ['ERR rx overflow']


def replay(name, frames, plan, timing=False):
    path = root / 'evidence/uart' / ('2026-12-20_'+name+'.jsonl')
    events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    check(events[0][1]=='BEGIN' and events[0][2][1:3]==['COM7','115200 8N1'], name)
    pending, last, n = '', -1, 0
    tx, replies, tags, checks, results, prefixes = [], [], [], [], [], []
    for t, event, data in events:
        check(t >= last and event != 'FAIL', f'{name}: event {t}')
        last = t
        if event == 'TX':
            tx.append(data)
            replies.append([])
            tags.append('')
        elif event == 'RX':
            pending += data
            while '\n' in pending:
                line, pending = pending.split('\n',1)
                if ',' in line:
                    f = list(map(float,line.split(',')))
                    check(len(f)==12 and f[6]==1 and 0<=f[11]<500 and
                          all(f[j]==0 for j in (1,2,3,5,7,8,9,10)), f'{name}: CUT at {t}')
                    if not timing or len(tx)>=2:
                        check(f[0]==f[4]==0, f'{name}: target at {t}')
                    n += 1
                    if tags:
                        tags[-1] += 'T'
                else:
                    check(replies and line.endswith('\r'), f'{name}: malformed reply')
                    replies[-1].append(line[:-1])
                    tags[-1] += 'H'
        elif event == 'CHECK':
            checks.append((data['case'], data['got']))
        elif event == 'RESULT':
            results.append(data)
        elif event == 'PREFIX':
            prefixes.append(data)
    check(not pending and n==frames+1, f'{name}: raw frame count {n}')
    check(len(tx)==len(plan), f'{name}: TX count')
    for i, (case, sent, expected) in enumerate(plan):
        check(tx[i]==sent and replies[i]==expected, f'{name}: {case} write {i+1}')
    if timing:
        check(events[-1][1:]==['COMPLETE',frames], name+' incomplete')
        return results, [tag.strip('T') for tag,s in zip(tags,tx) if s=='help\n'*3]
    total = sum(map(len,replies))
    summary = dict(cases=len(set(x[0] for x in plan)),replies=total,telemetry=frames)
    check(events[-1][1:]==['PASS',summary], name+' summary')
    check(checks==[(c,r) for c,s,r in plan],name+' checks')
    check(prefixes==[dict(case=c,complete=32,numbered=28) for c,s,r in plan if r==flood],name+' prefixes')
    print('PASS', name, summary)


def main():
    for name, frames, cases in [('165908_735225_uart_rx_burst',148,CASES),
                                ('165924_571619_uart_rx_invalid',185,INVALID_CASES),
                                ('165940_530398_uart_rx_overflow',125,OVERFLOW_CASES)]:
        plan = [(c,s,flood if c.startswith('flood_') else r) for c,parts in cases for s,r in parts]
        replay(name,frames,plan)
    for stamp,frames,slower,stats,first,second in runs:
        single = 'STAT count=245 min=50 max=53 avg=50.02 over50=3 over55=0 over60=0' if slower else BASE
        high = 'STAT count={} min=50 max={} avg={} over50={} over55={} over60={}'.format(*stats)
        plan = [('init','reset\n',['OK reset']),('probe','help\n',[NEW_HELP])]
        want = []
        for phase,k,stat in [('baseline',0,BASE),('single',1,single),('burst3',3,high)]:
            plan.append((phase,'stat reset\n',['OK stat reset']))
            if k:
                plan.extend([(phase,'help\n'*k,[NEW_HELP]*k)]*120)
            plan.append((phase,'stat\n',[stat]))
            want.append([phase,120*k,stat])
        results, tags = replay(stamp+'_uart_rx_timing',frames,plan,True)
        check(results==want and tags.count('HTHH')==first and tags.count('HHTH')==second
              and tags.count('HHH')==120-first-second,stamp+' timing')
        print('PASS',stamp,high,'interleaved',first+second)
    for label,group in [('before',runs[:2]),('after',runs[2:])]:
        n = sum(row[3][0] for row in group)
        avg = sum(row[3][0]*float(row[3][2]) for row in group)/n
        pct = [100*sum(row[3][i] for row in group)/n for i in (3,4,5)]
        print(label,n,f'avg~{avg:.2f}', 'over50/55/60:',' '.join(f'{x:.2f}%' for x in pct))
    image = root/'evidence/plots/2026-12-20_uart_rx_quota.png'
    check(hashlib.sha256(image.read_bytes()).hexdigest() ==
          '9cc5a45255de5ca492f1a4992f4f231fd91d80eb0bf45ca8be1b616c96dca5d1', 'plot changed')
    print('PASS quota plot')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, IndexError, KeyError, TypeError) as exc:
        sys.exit(f'FAIL: {exc}')
