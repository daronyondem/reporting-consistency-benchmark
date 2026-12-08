"""Render the headline consistency-and-latency comparison from the audited suite analysis.

Local analysis only; does not connect to either database or alter measured evidence.
Run with .bootstrap/plotting/bin/python scripts/plot_consistency_story.py.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
ORDER = ["ch_direct", "ch_publication", "sf_transaction"]
LABELS = [
    "ClickHouse\nIndependent writes",
    "ClickHouse\nPublication coordination",
    "Snowflake\nNative transactions",
]
COLORS = ["#C1A14B", "#C1A14B", "#1684B4"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "results/consistency-suite/analysis-v1.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/figures")
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    modes = data["modes"]
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#C9D2D9",
        "text.color": "#173040",
        "axes.labelcolor": "#173040",
        "xtick.color": "#3F5360",
        "ytick.color": "#3F5360",
    })
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 6.7))
    values = [
        [100 * modes[m]["overall"]["incorrect_fraction_of_returned"] for m in ORDER],
        [1000 * modes[m]["overall"]["p50_seconds"] for m in ORDER],
    ]
    titles = ["Observed consistency violations", "Median report response"]
    units = ["Reports violating the declared contract (%)", "Complete client response (ms)"]
    for j, ax in enumerate(axes):
        ax.bar(range(3), values[j], width=.57, color=COLORS, zorder=3)
        for i, mode in enumerate(ORDER):
            overall = modes[mode]["overall"]
            if j == 0:
                text = f'{values[j][i]:.2f}%\n{overall["incorrect"]:,} / {overall["returned"]:,}'
                if values[j][i] == 0:
                    ax.scatter(i, 0, s=55, color=COLORS[i], zorder=4, clip_on=False)
            else:
                text = f"{values[j][i]:.1f} ms"
            ax.annotate(text, (i, values[j][i]), xytext=(0, 9),
                        textcoords="offset points", ha="center", va="bottom",
                        fontsize=11, fontweight="bold", linespacing=1.5)
        ax.set(xticks=range(3), xticklabels=LABELS, ylabel=units[j],
               ylim=(0, 4.65 if j == 0 else 360), xlim=(-.6, 2.6))
        ax.set_title(titles[j], loc="left", fontsize=14, fontweight="bold", pad=17)
        ax.grid(axis="y", color="#E3E8EC", zorder=0)
        ax.tick_params(axis="both", length=0, pad=9)
        ax.tick_params(axis="x", labelsize=10)
    fig.text(.065, .947, "Consistent reporting through a failed business refresh",
             fontsize=19, fontweight="bold")
    fig.text(.065, .899,
             "Same data, report schedule, and injected failure · 1,800 reports per implementation",
             fontsize=11, color="#4F626F")
    fig.text(.065, .135,
             "Publication coordination raised ClickHouse's median by 61.4%.\n"
             "Snowflake's median was 6.7% lower than coordinated ClickHouse's.",
             fontsize=11, fontweight="bold", linespacing=1.6)
    fig.text(.065, .045,
             "3 × 5-minute runs each · One deliberate failure per run; these are not production error rates.\n"
             "Washington client → AWS us-east-1 · Warm data; result caching disabled · Full controls and p95 in the technical report.",
             fontsize=9, color="#52636E", linespacing=1.5)
    fig.subplots_adjust(left=.065, right=.97, bottom=.31, top=.80, wspace=.26)
    output = args.output_dir
    output.mkdir(exist_ok=True)
    for suffix in ("png", "svg"):
        target = output / f"consistency-story-v3.{suffix}"
        fig.savefig(target, dpi=180, facecolor="white")
        if suffix == "svg":
            target.write_text("\n".join(line.rstrip() for line in target.read_text().splitlines()) + "\n")
    plt.close(fig)
    print("Created docs/figures/consistency-story-v3.png and .svg from existing analysis")


if __name__ == "__main__":
    main()
