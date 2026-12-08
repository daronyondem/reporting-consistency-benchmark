"""Render the two measured coordination paths compared in the benchmark.

Local illustration only; imports no benchmark adapters and contacts no services.
Run with .bootstrap/plotting/bin/python scripts/plot_consistency_architecture.py.
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
INK = "#173040"
MUTED = "#52636E"
BLUE = "#1684B4"
GOLD = "#A58531"


def box(ax, x, y, width, height, title, body, color, fill):
    ax.add_patch(FancyBboxPatch(
        (x, y), width, height, boxstyle="round,pad=0.008,rounding_size=0.014",
        facecolor=fill, edgecolor=color, linewidth=1.3,
    ))
    ax.text(x + width / 2, y + height * .73, title, ha="center", va="center",
            fontsize=13, fontweight="bold", color=INK)
    ax.text(x + width / 2, y + height * .32, body, ha="center", va="center",
            fontsize=11, linespacing=1.5, color=INK)


def arrow(ax, x, top, bottom, color):
    ax.add_patch(FancyArrowPatch((x, top), (x, bottom), arrowstyle="-|>",
                                mutation_scale=16, linewidth=1.5, color=color))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/figures")
    args = parser.parse_args()
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    fig, ax = plt.subplots(figsize=(13.2, 7.8))
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")
    fig.subplots_adjust(left=.025, right=.975, top=.98, bottom=.025)

    ax.text(.025, .956, "Where the reporting consistency rule lives",
            fontsize=21, fontweight="bold", va="top")
    ax.text(.025, .9, "The two coordinated implementations tested in the benchmark",
            fontsize=12, color=MUTED, va="top")

    columns = [(.035, BLUE, "#EFF7FB"), (.545, GOLD, "#FBF7EB")]
    width = .42
    for (x, color, _), label in zip(columns, ["SNOWFLAKE", "CLICKHOUSE"]):
        ax.text(x, .818, label, fontsize=14, fontweight="bold", color=color)

    x, color, fill = columns[0]
    box(ax, x, .608, width, .161, "Writer: grouped updates",
        "BEGIN TRANSACTION\nCustomer MERGE + quota UPDATE", color, fill)
    box(ax, x, .376, width, .145, "Native transaction boundary",
        "Success: COMMIT both updates\nFailure: explicit ROLLBACK", color, fill)
    box(ax, x, .132, width, .153, "Report reader",
        "One joined SELECT over committed tables\n1 SQL call per report", color, fill)

    x, color, fill = columns[1]
    box(ax, x, .608, width, .161, "Writer: stage versions",
        "Append customer rows\nAppend quota rows", color, fill)
    box(ax, x, .376, width, .145, "Application publication ledger",
        "Success: append committed-version marker\nFailure: withhold marker", color, fill)
    box(ax, x, .132, width, .153, "Report reader",
        "Fetch published versions → filtered SELECT\n2 SQL calls per report", color, fill)

    # These are implementation stages, not latency-proportional quantities.
    for x, color, _ in columns:
        arrow(ax, x + width / 2, .593, .537, color)
        arrow(ax, x + width / 2, .36, .301, color)
    ax.text(.025, .052,
            "Writer operations are separate from the report-call counts. Both designs passed all 1,800 consistency checks.",
            fontsize=10, color=MUTED)
    output = args.output_dir
    output.mkdir(exist_ok=True)
    for suffix in ("png", "svg"):
        target = output / f"consistency-architecture-v4.{suffix}"
        fig.savefig(target, dpi=180, facecolor="white")
        if suffix == "svg":
            target.write_text("\n".join(line.rstrip() for line in target.read_text().splitlines()) + "\n")
    plt.close(fig)
    print("Created docs/figures/consistency-architecture-v4.png and .svg")


if __name__ == "__main__":
    main()
