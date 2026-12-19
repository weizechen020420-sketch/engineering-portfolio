"""Draw a pair-level summary from WearCheck's exported JSON using only Python."""
import argparse
from collections import Counter
import json
from pathlib import Path

COLORS = {'PASS': '#80e1c4', 'FAIL': '#ffa287', 'REVIEW': '#f8d384'}
DARK = '#123540'


def chart(report):
    pairs = sorted(report['devices'], key=lambda row: row['device'])
    if [row['device'] for row in pairs] != [f'E{i:02d}' for i in range(1, 25)]:
        raise ValueError('Expected exactly one pair per device, E01–E24')
    if report['source'] != 'synthetic':
        raise ValueError('Publish only the synthetic fixture')
    for fw, field in [('A', 'before'), ('B', 'after')]:
        observed = Counter(d[field] for d in pairs)
        if dict(observed) != report['summary'][fw] or not set(observed) <= COLORS.keys():
            raise ValueError('Device outcomes disagree with summary')
    changed = [d['device'] for d in pairs if d['before'] == 'PASS' and d['after'] == 'FAIL']
    counts = [report['summary'][fw].get('PASS', 0) for fw in 'AB']
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 330" role="img">',
             '<title>Paired earbud firmware checks by device</title>',
             '<rect width="1100" height="330" rx="18" fill="#102e3a"/>',
             '<g font-family="system-ui, sans-serif">']

    def text(x, y, label, size=17, color='#e8f3f2', anchor='start', weight=500):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{label}</text>')

    text(40, 41, 'WEARCHECK   /   24 PAIRED DEVICES', 16, '#8ed8cd', weight=650)
    text(1060, 41, 'SYNTHETIC BENCH DATA', 15, '#b5cbcf', 'end')
    text(40, 88, f'Passing devices  {counts[0]} → {counts[1]}', 33, weight=680)
    for i, (outcome, color) in enumerate(COLORS.items()):
        x = 686 + i * 124
        parts.append(f'<circle cx="{x}" cy="78" r="6" fill="{color}"/>')
        text(x + 14, 84, outcome, 16)
    text(40, 144, 'Unit', 16, '#b5cbcf')
    for y, fw in [(188, 'A'), (239, 'B')]:
        text(40, y, f'Build {fw}', 19, weight=600)
    for i, row in enumerate(pairs):
        x = 145 + i * 39
        text(x, 144, row['device'][1:], 16, '#c2d6da', 'middle')
        for field, y in [('before', 181), ('after', 232)]:
            status = row[field]
            parts.append(f'<rect x="{x-16}" y="{y-20}" width="32" height="40" '
                         f'rx="5" fill="{COLORS[status]}"/>')
            text(x, y + 7, status[0], 18, DARK, 'middle', 700)
        if row['device'] in changed:
            parts.append(f'<path d="M{x} 257l-6 10h12z" fill="#ffa287"/>')
    text(40, 303, 'New failures  ·  ' + (', '.join(changed) if changed else 'none'), 19, '#ffb69c', weight=600)
    text(1060, 303, 'Each column follows the same physical pair across builds.', 16, '#c1d6db', 'end')
    return '\n'.join(parts + ['</g></svg>', ''])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    drawing = chart(json.loads(args.report.read_bytes()))
    if args.check:
        if drawing.encode() != Path(__file__).with_name('paired.svg').read_bytes():
            parser.error('Saved chart differs from the report')
    else:
        print(drawing, end='')
