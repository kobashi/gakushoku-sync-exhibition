"""Compare aquarium-jitter/1 rendered viewpoints on a common time grid."""
import argparse
from bisect import bisect_left
import json
import math


def frames(log):
    if log.get('format') != 'aquarium-jitter/1':
        raise ValueError('aquarium-jitter/1 のログが必要です')
    panels = {i: {} for i in range(1, 7)}
    for row in log['rows']:
        detail = row.get('detail') or {}
        if not detail.get('clock'):
            continue
        local, server = detail['clock'][0][:2]
        if server is None:
            continue
        for t, _, _, _, x, y, z in detail.get('frames', []):
            if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (t, x, y, z)):
                panels[row['panel']][server - log['first'] + (t - local)] = (x, y, z)
    return panels


def sample(times, points, t):
    i = bisect_left(times, t)
    if i < len(times) and times[i] == t:
        return points[t]
    if i == 0 or i == len(times):
        return None
    a, b = times[i-1:i+1]
    if b - a > 100:
        return None
    return tuple(x + (y-x)*(t-a)/(b-a) for x, y in zip(points[a], points[b]))


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values)*fraction)-1]


def metrics(points):
    times = sorted(points)
    still = [sample(times, points, t) for t in range(2000, 29001, 50)]
    pairs = [(a, b) for a, b in zip(still, still[5:]) if a and b]
    xs = [p[0] for t in range(31000, 59001, 50)
          for p in [sample(times, points, t)] if p]
    span = percentile(xs, .95) - percentile(xs, .05) if len(xs) >= 450 else None
    delta = [percentile([abs(a[i]-b[i]) for a, b in pairs], .95)
             for i in range(3)] if pairs else None
    return len(pairs)/(len(still)-5), delta, span


def compare(logs):
    settings = []
    results = []
    for log in logs:
        panels = frames(log)
        config = log['settings'][0]['value']
        settings.append(config)
        print(log['version'], config.get('fusion'), '%.1fs' % ((log['last']-log['first'])/1000),
              '欠落報告', len(log['gaps']), '印', len(log['marks']))
        observations = [r for r in log['rows'] if 2000 <= r['at'] - log['first'] <= 29000]
        if observations:
            tracked = sum(r['owner'] is not None for r in observations) / len(observations)
            multi = sum(r['source'] == 'multi' for r in observations) / len(observations)
            print('静止区間の記録行　追跡中 %.1f%%　三角測量採用 %.1f%%' % (100*tracked, 100*multi))
            if tracked < .95:
                print('注意　追跡ロストを含むため変位の小ささだけで判定しない')
        if len(log['settings']) > 1:
            print('注意　記録途中に設定変更あり')
        print('台  静止区間の有効率  250ms変位p95 XYZ(cm)  移動区間の横幅(cm)')
        results.append({})
        for panel, points in panels.items():
            rate, delta, span = metrics(points)
            results[-1][panel] = (rate, delta)
            values = ' '.join('%.3f' % v for v in delta) if delta else '欠測'
            print(panel, '%6.1f%%' % (100*rate), values,
                  '%.1f' % span if span is not None else '欠測', '※' if rate < .8 else '')
    if len(logs) == 2:
        a, b = settings
        diff = sorted(k for k in set(a) | set(b) if k != 'fusion' and a.get(k) != b.get(k))
        if diff or a.get('fusion') == b.get('fusion') or logs[0]['version'] != logs[1]['version']:
            print('注意　版・推定方式・その他の設定差を確認', *diff)
        print('静止時p95の差（2本目 − 1本目、XYZ cm、両方の有効率80%以上）')
        for panel, (rate, a) in results[0].items():
            other, b = results[1][panel]
            if min(rate, other) >= .8:
                print(panel, *('%+.3f' % (y-x) for x, y in zip(a, b)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first')
    parser.add_argument('second', nargs='?')
    args = parser.parse_args()
    try:
        logs = []
        for path in filter(None, (args.first, args.second)):
            with open(path, encoding='utf8') as f:
                logs.append(json.load(f))
        compare(logs)
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError) as exc:
        parser.error('ログを確認してください %s' % exc)
