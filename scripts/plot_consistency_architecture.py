"""Render the architectural and operational-footprint comparison for consistent reporting.

Local illustration using audited run metrics; contacts no external services.
Run with .bootstrap/plotting/bin/python scripts/plot_consistency_architecture.py.
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]

INK = "#142836"
MUTED = "#52636E"
BLUE = "#1178A4"
BLUE_FILL = "#EDF6FA"
GOLD = "#A67316"
GOLD_FILL = "#FDF8EC"
CRIMSON = "#B83B2A"
CRIMSON_FILL = "#FDF0EE"


def card(ax, x, y, width, height, title, body, edge, fill, title_color=INK, lw=1.35):
    ax.add_patch(FancyBboxPatch(
        (x, y), width, height,
        boxstyle="round,pad=0.008,rounding_size=0.014",
        facecolor=fill, edgecolor=edge, linewidth=lw,
    ))
    ax.text(
        x + 0.018, y + height - 0.026, title,
        ha="left", va="top", fontsize=11.8, fontweight="bold", color=title_color,
    )
    ax.text(
        x + 0.018, y + height - 0.062, body,
        ha="left", va="top", fontsize=10.0, linespacing=1.45, color=INK,
    )


def down_arrow(ax, x, y_top, y_bot, color):
    ax.add_patch(FancyArrowPatch(
        (x, y_top), (x, y_bot),
        arrowstyle="-|>", mutation_scale=14, linewidth=1.6, color=color,
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/figures")
    args = parser.parse_args()

    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    fig, ax = plt.subplots(figsize=(14.4, 8.4))
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)

    # Header
    ax.text(
        0.025, 0.962,
        "What it takes to guarantee 0% inconsistent reports",
        fontsize=20.0, fontweight="bold", va="top", color=INK,
    )
    ax.text(
        0.025, 0.913,
        "Database-enforced transactions in Snowflake vs. custom application-level MVCC in the tested ClickHouse Cloud design",
        fontsize=11.2, color=MUTED, va="top",
    )

    left_x, right_x = 0.025, 0.52
    col_w = 0.455

    # Column headers
    ax.text(left_x, 0.848, "SNOWFLAKE  ·  Native Transactions", fontsize=13.5, fontweight="bold", color=BLUE)
    ax.text(left_x, 0.818, "Consistency lives in the database engine", fontsize=10.0, color=MUTED)

    ax.text(right_x, 0.848, "CLICKHOUSE CLOUD  ·  DIY Publication Layer", fontsize=13.5, fontweight="bold", color=GOLD)
    ax.text(right_x, 0.818, "Consistency rebuilt across writer, ledger, and reader SQL", fontsize=10.0, color=MUTED)

    # --- LEFT COLUMN: Snowflake (clean 2-step + footprint) ---
    card(
        ax, left_x, 0.595, col_w, 0.192,
        "1. Writer: atomic multi-table transaction",
        "BEGIN TRANSACTION\n"
        "  • MERGE 10,000 customer assignments\n"
        "  • UPDATE 100 territory quotas\n"
        "Success → COMMIT     Failure → explicit ROLLBACK",
        BLUE, BLUE_FILL,
    )
    down_arrow(ax, left_x + col_w / 2, 0.585, 0.525, BLUE)

    card(
        ax, left_x, 0.352, col_w, 0.162,
        "2. Reader & BI tools: 1 plain SQL JOIN",
        "SELECT ... FROM sales JOIN customers JOIN quotas\n"
        "  • Zero version-pinning logic in dashboards or ad-hoc SQL\n"
        "  • Works out of the box with standard BI tools & SQL agents",
        BLUE, BLUE_FILL,
    )

    # Snowflake measured footprint box
    card(
        ax, left_x, 0.082, col_w, 0.222,
        "Measured 5-minute footprint (per run)",
        "• Tables managed:  2 business tables (no custom ledger)\n"
        "• Report SQL calls:  1,800 total (1 query / report)\n"
        "• Table row bloat:  0 dead rows (stays 100,000 customers)\n"
        "• Active dimension size:  303 KB → 315 KB (+4%)\n"
        "• Median report latency:  272.4 ms (0 / 1,800 wrong)",
        "#1E7E5A", "#EEF8F3", title_color="#155E43",
    )

    # --- RIGHT COLUMN: ClickHouse (rejected tx banner + 3 custom steps + footprint) ---
    ax.add_patch(FancyBboxPatch(
        (right_x, 0.744), col_w, 0.045,
        boxstyle="round,pad=0.006,rounding_size=0.010",
        facecolor=CRIMSON_FILL, edgecolor="#E2A9A1", linewidth=1.1,
    ))
    ax.text(
        right_x + 0.016, 0.766,
        "Native BEGIN TRANSACTION  →  Rejected (Code 48: NOT_IMPLEMENTED)",
        ha="left", va="center", fontsize=9.8, fontweight="bold", color=CRIMSON,
    )

    card(
        ax, right_x, 0.600, col_w, 0.124,
        "1. Writer: append versioned history rows",
        "• Append +10,000 customer rows + 100 quota rows per update\n"
        "• On failure: 10,000 uncommitted rows remain in customer table",
        GOLD, GOLD_FILL,
    )
    down_arrow(ax, right_x + col_w / 2, 0.592, 0.562, GOLD)

    card(
        ax, right_x, 0.448, col_w, 0.104,
        "2. Custom ledger table (_published)",
        "• App writes committed version ID only after both tables succeed\n"
        "• Failed refresh withholds marker so readers skip orphan version",
        GOLD, GOLD_FILL,
    )
    down_arrow(ax, right_x + col_w / 2, 0.440, 0.410, GOLD)

    card(
        ax, right_x, 0.272, col_w, 0.128,
        "3. Reader: 2 round-trips + custom argMax SQL",
        "• Query 1: SELECT DISTINCT version FROM _published\n"
        "• Query 2: Rewrite every report with argMax(..., version)\n"
        "  and WHERE version IN (...) across both dimension tables",
        GOLD, GOLD_FILL,
    )

    # ClickHouse measured footprint box
    card(
        ax, right_x, 0.082, col_w, 0.168,
        "Measured 5-minute footprint (per run)",
        "• Tables & queries:  3 tables (+1 ledger) · 3,600 SQL calls (2×)\n"
        "• Row & byte growth:  100k → 150k rows (+50%, incl. 10k dead failed\n"
        "  rows) · 133 KB → 593 KB (4.5× active bytes; needs cleanup logic)\n"
        "• Median latency:  292.0 ms (+61.4% vs. uncoordinated ClickHouse)",
        CRIMSON, "#FFF6F4", title_color=CRIMSON,
    )

    # Honest methodological footnote
    ax.text(
        0.025, 0.022,
        "Metrics above are exact observations from the matched 3 × 5-minute consistency suite. Single-query version subqueries, cached version metadata, or remodeling both\n"
        "entities into a single table for atomic block insertion are untested ClickHouse alternatives—each shifting schema or freshness logic into application design.",
        fontsize=8.8, color=MUTED, linespacing=1.38,
    )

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
