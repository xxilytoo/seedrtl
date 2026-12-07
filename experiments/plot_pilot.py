"""Plot paired reference-RTL coverage curves from an executed pilot."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    all_rows = json.loads(args.pilot.read_text(encoding="utf-8"))
    runs = [row for row in all_rows if row["variant"] == "reference"]
    seeds = sorted({row["seed"] for row in runs})
    if not seeds:
        parser.error("pilot JSON must include at least one reference RTL trial")

    styles = {
        "random": {"label": "Random", "color": "#165881", "linewidth": 2.8},
        "guided": {"label": "Coverage-guided", "color": "#ad471e", "linewidth": 1.8, "linestyle": "--"},
    }
    figure, panels = plt.subplots(1, len(seeds), sharex=True, sharey=True, squeeze=False,
                                figsize=(3.7 * len(seeds), 3.8), layout="constrained")
    total = runs[0]["coverage_total"]
    for panel, seed in zip(panels[0], seeds):
        for method in styles:
            row, = [run for run in runs if run["seed"] == seed and run["method"] == method]
            y = [0, *row["coverage_curve"]]
            panel.step(range(len(y)), y, where="post", **styles[method])
        panel.set_title(f"Seed {seed}")
        panel.set_ylim(0, total + 0.7)
        panel.set_yticks([*range(0, total, 4), total])
        panel.grid(axis="y", alpha=0.22)
        panel.spines[["top", "right"]].set_visible(False)
    warmup = json.loads(args.pilot.with_name("settings.json").read_text(encoding="utf-8"))["warmup"]
    for panel in panels[0]:
        panel.axvline(warmup, color="#777777", linewidth=1, linestyle=":")
    panels[0, 0].set_ylabel("Unique functional bins")
    panels[0, -1].legend(loc="lower right", frameon=False)
    figure.suptitle(f"FIFO coverage by test count · first {warmup} tests shared")
    figure.supxlabel("Test sequences executed")
    figure.savefig(args.out, dpi=190)
    plt.close(figure)


if __name__ == "__main__":
    main()
