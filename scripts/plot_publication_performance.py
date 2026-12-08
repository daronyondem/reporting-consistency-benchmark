"""Plot every measured repetition; run in the separate plotting environment."""

import argparse
import json
from pathlib import Path
import platform

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'results/publication-performance/analysis-v1.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=SOURCE)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs/figures')
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    output = args.output_dir
    output.mkdir(exist_ok=True)
    colors = {'snowflake': '#1678a5', 'clickhouse': '#9c6500'}
    labels = {'snowflake': 'Snowflake', 'clickhouse': 'ClickHouse'}
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10,
                         'axes.spines.top': False, 'axes.spines.right': False})
    fig, axes = plt.subplots(1, 3, figsize=(12.8, 5.6))
    for ax, key, title in zip(axes[:2], ('per_run_p50_seconds', 'per_run_p95_seconds'),
                               ('Typical response (median)', 'Slower response (p95)')):
        for name, offset in [('snowflake', -.055), ('clickhouse', .055)]:
            values = [v * 1000 for v in data['platforms'][name][key]]
            ax.plot([r + offset for r in (1, 2, 3)], values, marker='o',
                    color=colors[name], label=labels[name], linewidth=1.4)
        ax.set(title=title, ylabel='Milliseconds · lower is faster', xlabel='Repetition',
               xticks=[1, 2, 3], ylim=(0, None))
        ax.grid(axis='y', alpha=.2)
    ax = axes[2]
    for x, name in enumerate(('snowflake', 'clickhouse'), start=1):
        values = data['platforms'][name]['publication_confirmation_seconds']
        offsets = [-.12, -.04, .04, .12] * 3
        ax.scatter([x + offset for offset in offsets], values,
                   color=colors[name], s=28, alpha=.8)
        median = data['platforms'][name]['publication_confirmation_median_seconds']
        ax.hlines(median, x - .22, x + .22, color=colors[name], linewidth=2)
    ax.set(title='Complete change confirmed', ylabel='Seconds · lower is faster',
           xticks=[1, 2], xticklabels=['Snowflake', 'ClickHouse'],
           xlabel='12 successful changes per platform', ylim=(0, None), xlim=(.55, 2.45))
    ax.grid(axis='y', alpha=.2)
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, loc='upper center',
               bbox_to_anchor=(.51, .91), ncol=2)
    fig.suptitle('Coherent territory and quota reports: all three repetitions',
                 x=.045, ha='left', fontsize=15, fontweight='bold')
    passed = all(p['qualifying'] == p['offered'] for p in data['platforms'].values())
    line = ('Both systems: 1,800 / 1,800 correct, fresh reports within 2 seconds.' if passed else
            'See the report for all correctness, freshness, error and response-target outcomes.')
    fig.text(.045, .11, line, fontsize=10)
    fig.text(.045, .03,
             '1M sales · 2 reports/s · 3 × 5 min per platform · Washington client → AWS us-east-1\n'
             'Publication = two consecutive 1 Hz observations; an upper bound, not exact commit latency.',
             fontsize=9, color='#444444')
    fig.tight_layout(rect=(.025, .19, .99, .84), w_pad=2)
    for extension in ('png', 'svg'):
        fig.savefig(output / f'coherent-report-performance-v1.{extension}', dpi=180)
    (ROOT / 'results/publication-performance/plot-environment.json').write_text(
        json.dumps({'python': platform.python_version(), 'matplotlib': matplotlib.__version__,
                    'input': str(SOURCE.relative_to(ROOT)),
                    'environment': 'Separate ignored .bootstrap/plotting; measurement uv.lock unchanged'}, indent=2) + '\n')
    print(str(output / 'coherent-report-performance-v1.png'))


if __name__ == '__main__':
    main()
