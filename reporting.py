"""
Reporting for the Key Information Extractor evaluation.

Deliberately scoped: 3 plots + presentation-ready tables, each tied to a metric we
already compute. Plots are communication aids; the CSV/JSON outputs remain the
source of truth. Isolated here so the core evaluation stays dependency-light
(matplotlib is only needed for reporting).

Outputs (results/):
  plot_field_accuracy.png        exact vs lenient accuracy per field
  plot_failure_types.png         distribution of failure_type
  plot_confidence_calibration.png accuracy by confidence bucket
  table_summary.png / .csv       headline metrics
  table_errors.png / .csv        per-row error table (real errors only, with row #)
"""

import matplotlib
matplotlib.use("Agg")  # headless / no display
import matplotlib.pyplot as plt

# Colour intent: green = correct/harmless, amber = formatting, red = real error.
C_GREEN, C_AMBER, C_RED, C_BLUE = "#2e8b57", "#e0a800", "#c0392b", "#2c6fbb"

REAL_ERRORS = {"wrong_person", "wrong_date", "wrong_action", "multi_actor",
               "invalid_json", "schema_error"}
FAILURE_COLOURS = {
    "none": C_GREEN, "format_variance": C_AMBER, "wrong_person": C_RED,
    "wrong_date": C_RED, "wrong_action": C_RED, "multi_actor": C_RED,
    "invalid_json": "#7d3c98", "schema_error": "#7d3c98",
}


# ---------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------

def plot_field_accuracy(summary, path):
    fields = ["person", "date", "action"]
    exact = [summary["field_accuracy"][f]["exact"] for f in fields]
    lenient = [summary["field_accuracy"][f]["lenient"] for f in fields]
    x = range(len(fields))
    w = 0.38

    fig, ax = plt.subplots(figsize=(7, 4.2))
    b1 = ax.bar([i - w / 2 for i in x], exact, w, label="Exact match", color="#9bb7d4")
    b2 = ax.bar([i + w / 2 for i in x], lenient, w, label="Lenient (normalised+fuzzy)", color=C_BLUE)
    for bars in (b1, b2):
        for r in bars:
            ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.02,
                    f"{r.get_height():.0%}", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(list(x)); ax.set_xticklabels([f.capitalize() for f in fields])
    ax.set_ylim(0, 1.1); ax.set_ylabel("Accuracy")
    ax.set_title("Field-level accuracy: exact vs lenient matching\n(gap = formatting noise, not real error)")
    ax.legend(loc="lower right"); ax.grid(axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def plot_failure_types(summary, path):
    counts = summary["failure_type_counts"]
    items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    labels = [k for k, _ in items]
    values = [v for _, v in items]
    colours = [FAILURE_COLOURS.get(k, "#888888") for k in labels]

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    bars = ax.bar(labels, values, color=colours)
    for r in bars:
        ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.3,
                str(int(r.get_height())), ha="center", va="bottom", fontsize=9)
    ax.set_ylabel("Rows")
    ax.set_title("Failure-type distribution\n(green=correct, amber=formatting only, red=real error)")
    ax.grid(axis="y", alpha=0.3)
    plt.setp(ax.get_xticklabels(), rotation=25, ha="right")
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def plot_confidence_calibration(summary, path):
    cal = summary["confidence_calibration"]
    buckets = sorted(cal.keys(), key=float)
    acc = [cal[b]["accuracy_lenient"] for b in buckets]
    ns = [cal[b]["n"] for b in buckets]

    fig, ax = plt.subplots(figsize=(7, 4.2))
    bars = ax.bar(buckets, acc, color=C_BLUE, width=0.5)
    for r, n in zip(bars, ns):
        ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.02,
                f"{r.get_height():.0%}\n(n={n})", ha="center", va="bottom", fontsize=9)
    # Perfect-calibration reference: accuracy should equal stated confidence.
    ax.plot([float(b) for b in buckets], [float(b) for b in buckets],
            "k--", marker="o", alpha=0.6, label="Perfect calibration")
    ax.set_xlabel("Reported confidence"); ax.set_ylabel("Actual accuracy (lenient)")
    ax.set_ylim(0, 1.1)
    ax.set_title("Confidence calibration: stated confidence vs actual accuracy\n(bars below line = overconfident)")
    ax.legend(loc="lower right"); ax.grid(axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


# ---------------------------------------------------------------------
# Tables (rendered as images for slides + saved as CSV)
# ---------------------------------------------------------------------

def _render_table(df, path, title, col_widths=None, fontsize=9, row_colours=None):
    n_rows = len(df) + 1
    fig_h = max(1.6, 0.4 * n_rows + 0.8)
    fig, ax = plt.subplots(figsize=(min(14, 1.6 + 1.7 * len(df.columns)), fig_h))
    ax.axis("off")
    ax.set_title(title, fontsize=12, fontweight="bold", pad=12)
    tbl = ax.table(cellText=df.values, colLabels=df.columns,
                   cellLoc="left", loc="center",
                   colColours=["#2c3e50"] * len(df.columns))
    tbl.auto_set_font_size(False); tbl.set_fontsize(fontsize); tbl.scale(1, 1.4)
    for (r, c), cell in tbl.get_cells().items() if hasattr(tbl, "get_cells") else tbl._cells.items():
        if r == 0:
            cell.set_text_props(color="white", fontweight="bold")
        elif row_colours is not None and (r - 1) < len(row_colours):
            cell.set_facecolor(row_colours[r - 1])
    if col_widths:
        for c, wfrac in enumerate(col_widths):
            for (r, cc), cell in tbl._cells.items():
                if cc == c:
                    cell.set_width(wfrac)
    fig.tight_layout(); fig.savefig(path, dpi=150, bbox_inches="tight"); plt.close(fig)


def table_summary(summary, png_path, csv_path):
    import pandas as pd
    fa = summary["field_accuracy"]; ag = summary["aggregate"]; va = summary["validity"]
    rows = [
        ("Valid JSON rate", f"{va['valid_json_rate']:.0%}"),
        ("Schema valid rate", f"{va['schema_valid_rate']:.0%}"),
        ("Missing-value issues", str(va["missing_value_issue_count"])),
        ("Person accuracy (exact / lenient)", f"{fa['person']['exact']:.0%} / {fa['person']['lenient']:.0%}"),
        ("Date accuracy (exact / lenient)", f"{fa['date']['exact']:.0%} / {fa['date']['lenient']:.0%}"),
        ("Action accuracy (exact / lenient)", f"{fa['action']['exact']:.0%} / {fa['action']['lenient']:.0%}"),
        ("Exact-triple accuracy", f"{ag['exact_triple_accuracy']:.0%}"),
        ("Lenient-triple accuracy", f"{ag['lenient_triple_accuracy']:.0%}"),
        ("Mean weighted score", f"{ag['mean_weighted_score']:.0%}"),
    ]
    df = pd.DataFrame(rows, columns=["Metric", "Value"])
    df.to_csv(csv_path, index=False)
    _render_table(df, png_path, "Evaluation Summary", col_widths=[0.62, 0.22], fontsize=10)
    return df


def table_errors(df_eval, png_path, csv_path):
    """Per-row table of REAL errors only (excludes 'none' and 'format_variance')."""
    import pandas as pd
    mask = df_eval["failure_type"].isin(REAL_ERRORS)
    err = df_eval[mask].copy()
    err.insert(0, "row", err.index + 1)  # 1-based row number matching the CSV

    def short(s, n=42):
        s = "" if s is None else str(s)
        return s if len(s) <= n else s[: n - 1] + "…"

    out = pd.DataFrame({
        "row": err["row"],
        "failure_type": err["failure_type"],
        "field": err.apply(lambda r: "person" if not r["person_correct"]
                           else ("action" if not r["action_correct"]
                           else ("date" if not r["date_correct"] else "-")), axis=1),
        "expected": err.apply(lambda r: short(
            r["expected_person"] if not r["person_correct"]
            else (r["expected_action"] if not r["action_correct"]
            else r["expected_date"])), axis=1),
        "got": err.apply(lambda r: short(
            r["person"] if not r["person_correct"]
            else (r["action"] if not r["action_correct"]
            else r["date"])), axis=1),
        "conf": err["confidence"],
    })
    out.to_csv(csv_path, index=False)
    row_colours = ["#fdecea" if i % 2 == 0 else "#fbd8d4" for i in range(len(out))]
    _render_table(out, png_path, "Per-row error table (real errors only)",
                  col_widths=[0.06, 0.16, 0.10, 0.30, 0.30, 0.08],
                  fontsize=8, row_colours=row_colours)
    return out


def generate_all(df_eval, summary, results_dir):
    """Generate every plot and table. Returns list of written paths."""
    p = results_dir
    written = []
    plot_field_accuracy(summary, p / "plot_field_accuracy.png"); written.append("plot_field_accuracy.png")
    plot_failure_types(summary, p / "plot_failure_types.png"); written.append("plot_failure_types.png")
    plot_confidence_calibration(summary, p / "plot_confidence_calibration.png"); written.append("plot_confidence_calibration.png")
    table_summary(summary, p / "table_summary.png", p / "table_summary.csv"); written += ["table_summary.png", "table_summary.csv"]
    table_errors(df_eval, p / "table_errors.png", p / "table_errors.csv"); written += ["table_errors.png", "table_errors.csv"]
    return written
