"""Render the two-act consistency and coordination-tax comparison from audited suite results.

Local analysis only; does not connect to either database or alter measured evidence.
Run with .bootstrap/plotting/bin/python scripts/plot_consistency_story.py.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

ROOT = Path(__file__).resolve().parents[1]

INK = "#142836"
MUTED = "#52636E"
BLUE = "#1178A4"
GOLD = "#B8862D"
CRIMSON = "#C43D2B"
SLATE_FILL = "#DCE3E9"
SLATE_EDGE = "#8C9BA8"


def ten_second_error_rates(analysis, mode):
    runs = [
        json.loads((ROOT / item["evidence"]).read_text())
        for item in analysis["per_run"]
        if item["mode"] == mode
    ]
    centers, rates, counts = [], [], []
    for bucket in range(30):
        lo, hi = bucket * 10, (bucket + 1) * 10
        returned = [
            r
            for run in runs
            for r in run["requests"]
            if lo <= r["scheduled_seconds"] < hi and r.get("status") == "ok"
        ]
        bad = sum(not r["correct"] for r in returned)
        centers.append(lo + 5)
        rates.append(100.0 * bad / len(returned) if returned else 0.0)
        counts.append((bad, len(returned)))
    return centers, rates, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "results/consistency-suite/analysis-v1.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/figures")
    args = parser.parse_args()

    data = json.loads(args.input.read_text())
    modes = data["modes"]

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10.5,
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": "#3F5360",
        "ytick.color": "#3F5360",
    })

    fig, (ax_left, ax_right) = plt.subplots(
        1, 2, figsize=(14.6, 7.5), gridspec_kw={"width_ratios": [1.18, 1.0]}
    )

    # --- LEFT PANEL: Act 1 — 10-second timeline showing the 93.3% corruption spike ---
    xs, ch_rates, ch_counts = ten_second_error_rates(data, "ch_direct")
    _, sf_rates, _ = ten_second_error_rates(data, "sf_transaction")

    ax_left.axvspan(180, 190, color="#FDECEC", zorder=1)
    for t_update in (60, 120, 190, 240):
        ax_left.axvline(t_update, color="#E3E8EC", linestyle="--", linewidth=0.9, zorder=1)

    ax_left.bar(xs, ch_rates, width=8.2, color=CRIMSON, alpha=0.88, zorder=3,
                label="ClickHouse independent writes (out of the box)")
    ax_left.plot([0, 300], [0, 0], color=BLUE, linewidth=3.2, zorder=4)
    ax_left.scatter(xs[::3] + [295], [0] * (len(xs[::3]) + 1), color=BLUE, s=26, zorder=5,
                    label="Snowflake native transactions (0.0% violations)")

    fail_bad, fail_tot = ch_counts[18]  # [180, 190)
    fail_pct = ch_rates[18]
    ax_left.annotate(
        f"{fail_pct:.1f}% wrong ({fail_bad}/{fail_tot} reports)\n"
        "during failed refresh (180–190 s)\n"
        "New customers joined to old quotas",
        xy=(185, fail_pct),
        xytext=(19, 76),
        fontsize=10,
        fontweight="bold",
        color=CRIMSON,
        linespacing=1.4,
        bbox={"boxstyle": "round,pad=0.45", "facecolor": "#FFF7F6", "edgecolor": "#E8B4AE", "linewidth": 1.0},
        arrowprops={"arrowstyle": "-|>", "color": CRIMSON, "lw": 1.4, "connectionstyle": "arc3,rad=-0.12"},
        zorder=6,
    )

    ax_left.annotate(
        "Normal update race\n(3.3% wrong)",
        xy=(65, ch_rates[6] + 0.4),
        xytext=(12, 27),
        fontsize=9.2,
        color="#7A2E22",
        linespacing=1.3,
        arrowprops={"arrowstyle": "->", "color": "#7A2E22", "lw": 1.0},
        zorder=6,
    )

    ax_left.annotate(
        "Snowflake native transactions\n0 / 1,800 wrong (0.0%)",
        xy=(118, 0.3),
        xytext=(72, 16),
        fontsize=9.1,
        fontweight="bold",
        color=BLUE,
        linespacing=1.3,
        arrowprops={"arrowstyle": "->", "color": BLUE, "lw": 1.2},
        zorder=6,
    )

    ax_left.set_xlim(0, 300)
    ax_left.set_ylim(-3, 106)
    ax_left.set_xticks([0, 60, 120, 180, 240, 300])
    ax_left.set_xticklabels(["0 s", "60 s\nupdate", "120 s\nupdate", "180 s\nFAIL", "240 s\nupdate", "300 s"])
    ax_left.set_ylabel("Reports returning inconsistent data (%)", fontsize=10.5)
    ax_left.set_title(
        "1. Out of the box: a failed step corrupts 93.3% of live reports",
        loc="left", fontsize=13.2, fontweight="bold", pad=14,
    )
    ax_left.spines["top"].set_visible(False)
    ax_left.spines["right"].set_visible(False)
    ax_left.spines["left"].set_color("#C9D2D9")
    ax_left.spines["bottom"].set_color("#C9D2D9")
    ax_left.grid(axis="y", color="#E6ECEF", zorder=0)
    ax_left.tick_params(axis="both", length=0, pad=6)

    # --- RIGHT PANEL: Act 2 — The DIY coordination latency tax ---
    ch_dir_ms = 1000.0 * modes["ch_direct"]["overall"]["p50_seconds"]
    ch_pub_ms = 1000.0 * modes["ch_publication"]["overall"]["p50_seconds"]
    sf_tx_ms = 1000.0 * modes["sf_transaction"]["overall"]["p50_seconds"]
    ch_pub_p95 = 1000.0 * modes["ch_publication"]["overall"]["p95_seconds"]
    sf_tx_p95 = 1000.0 * modes["sf_transaction"]["overall"]["p95_seconds"]
    tax_pct = 100.0 * data["comparisons"]["ch_pooled_median_increase_fraction"]
    sf_win_pct = 100.0 * data["comparisons"]["sf_pooled_median_reduction_vs_ch_publication"]

    y_positions = [2.15, 1.05, 0.0]
    bar_height = 0.52

    # Bar 1: Disqualified uncoordinated ClickHouse (muted + hatched)
    ax_right.barh(
        y_positions[0], ch_dir_ms, height=bar_height,
        facecolor=SLATE_FILL, edgecolor=SLATE_EDGE, hatch="///", linewidth=1.2, zorder=3,
    )
    ax_right.text(
        ch_dir_ms + 8, y_positions[0] + 0.08,
        f"{ch_dir_ms:.1f} ms  —  DISQUALIFIED",
        va="center", fontsize=10.5, fontweight="bold", color=CRIMSON,
    )
    ax_right.text(
        ch_dir_ms + 8, y_positions[0] - 0.13,
        "64 / 1,800 wrong reports (no transaction boundary)",
        va="center", fontsize=9.0, color=MUTED,
    )

    # Tax callout arrow between Bar 1 and Bar 2
    ax_right.add_patch(FancyArrowPatch(
        (ch_dir_ms, y_positions[0] - bar_height / 2 - 0.03),
        (ch_pub_ms, y_positions[1] + bar_height / 2 + 0.03),
        arrowstyle="-|>", mutation_scale=13, linewidth=1.6, color="#9E5800",
        connectionstyle="arc3,rad=0.12", zorder=5,
    ))
    ax_right.text(
        ch_dir_ms + 10, 1.60,
        f"+{tax_pct:.1f}% (+{ch_pub_ms - ch_dir_ms:.1f} ms) DIY ledger + 2-query tax",
        fontsize=9.3, fontweight="bold", color="#8A4B00",
        bbox={"boxstyle": "round,pad=0.26", "facecolor": "#FFF9EB", "edgecolor": "#E5C983", "linewidth": 0.9},
        zorder=6,
    )

    # Bar 2: ClickHouse + DIY publication coordination
    ax_right.barh(
        y_positions[1], ch_pub_ms, height=bar_height,
        facecolor=GOLD, edgecolor=GOLD, zorder=3,
    )
    ax_right.text(
        ch_pub_ms + 8, y_positions[1] + 0.08,
        f"{ch_pub_ms:.1f} ms",
        va="center", fontsize=11.5, fontweight="bold", color=INK,
    )
    ax_right.text(
        ch_pub_ms + 8, y_positions[1] - 0.13,
        f"0 / 1,800 wrong · 2 SQL calls/report · p95 {ch_pub_p95:.0f} ms",
        va="center", fontsize=9.0, color=MUTED,
    )

    # Bar 3: Snowflake native transactions
    ax_right.barh(
        y_positions[2], sf_tx_ms, height=bar_height,
        facecolor=BLUE, edgecolor=BLUE, zorder=3,
    )
    ax_right.text(
        sf_tx_ms + 8, y_positions[2] + 0.08,
        f"{sf_tx_ms:.1f} ms  ({sf_win_pct:.1f}% faster median)",
        va="center", fontsize=11.5, fontweight="bold", color=BLUE,
    )
    ax_right.text(
        sf_tx_ms + 8, y_positions[2] - 0.13,
        f"0 / 1,800 wrong · 1 SQL JOIN/report · p95 {sf_tx_p95:.0f} ms",
        va="center", fontsize=9.0, color=MUTED,
    )

    ax_right.set_yticks(y_positions)
    ax_right.set_yticklabels([
        "ClickHouse\nIndependent writes",
        "ClickHouse\n+ DIY app ledger",
        "Snowflake\nNative transactions",
    ], fontsize=10.2, fontweight="bold")
    ax_right.set_xlim(0, 695)
    ax_right.set_xticks([0, 100, 200, 300, 400])
    ax_right.set_ylim(-0.52, 2.68)
    ax_right.set_xlabel("Median complete client response (ms · lower is faster)", fontsize=10.5)
    ax_right.set_title(
        "2. DIY coordination erases ClickHouse's speed lead",
        loc="left", fontsize=12.8, fontweight="bold", pad=14,
    )
    ax_right.spines["top"].set_visible(False)
    ax_right.spines["right"].set_visible(False)
    ax_right.spines["left"].set_color("#C9D2D9")
    ax_right.spines["bottom"].set_color("#C9D2D9")
    ax_right.grid(axis="x", color="#E6ECEF", zorder=0)
    ax_right.tick_params(axis="both", length=0, pad=8)

    # --- Overall header & takeaway footer ---
    fig.text(
        0.035, 0.948,
        "When a two-table refresh fails: 93.3% wrong reports—or a +61.4% DIY coordination tax",
        fontsize=18.2, fontweight="bold", color=INK,
    )
    fig.text(
        0.035, 0.903,
        "Matched customer-territory benchmark · 1M sales, 100k customers, 100 quotas · 3 × 5-minute runs per mode (1,800 reports each)",
        fontsize=10.8, color=MUTED,
    )
    fig.text(
        0.035, 0.118,
        "Takeaway: ClickHouse Cloud rejected native multi-statement transactions. Building version pinning in app SQL eliminated corrupt reports,\n"
        "but added a 2-query path and +111.1 ms (+61.4%) median overhead—leaving Snowflake's 1-query native transaction path 6.7% faster at the median.",
        fontsize=10.3, fontweight="bold", color=INK, linespacing=1.45,
    )
    fig.text(
        0.035, 0.032,
        "Washington macOS client → AWS us-east-1 · Warm data; query-result caching disabled · An uncoordinated Snowflake autocommit control also failed (85.0% in the\n"
        "180–190 s window; 4.11% overall), confirming native transactions—not engine arithmetic—prevent partial visibility. These are workload observations, not production outage rates.",
        fontsize=8.7, color=MUTED, linespacing=1.42,
    )

    fig.subplots_adjust(left=0.056, right=0.978, bottom=0.255, top=0.805, wspace=0.31)
    output = args.output_dir
    output.mkdir(exist_ok=True)
    for suffix in ("png", "svg"):
        target = output / f"consistency-story-v3.{suffix}"
        fig.savefig(target, dpi=180, facecolor="white")
        if suffix == "svg":
            target.write_text("\n".join(line.rstrip() for line in target.read_text().splitlines()) + "\n")
    plt.close(fig)
    print("Created docs/figures/consistency-story-v3.png and .svg from audited analysis")


if __name__ == "__main__":
    main()
