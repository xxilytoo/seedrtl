"""Audit the final raw logs, export summary tables, and regenerate the five figures."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

from verification.stimulus import write_json
from .study_model import VISIBLE

ARMS = ("random", "guided", "initial", "feedback")
LABELS = ("Random", "Guided", "LLM initial", "LLM feedback")
COLORS = ("#55504a", "#087380", "#ad4c22", "#67509a")
DIFFICULT = {
    "fifo": ("full_reset_refill", "fill_drain_refill", "edge_values_after_full_reset"),
    "uart": ("stall_bad_overrun_drain", "bad_abort_consecutive", "alternating_bit_burst"),
}
DISPLAY = {
    "full_reset_refill": "Full reset, refill",
    "fill_drain_refill": "Fill, drain, refill",
    "edge_values_after_full_reset": "Reset, extreme values",
    "stall_bad_overrun_drain": "Stall, bad stop, overrun, drain",
    "bad_abort_consecutive": "Bad stop, abort, two frames",
    "alternating_bit_burst": "55–AA–55 burst",
}


def audit_log(path, result, budget, goals):
    tested = 0
    seen = set()
    first = {}
    profile = defaultdict(Counter)
    for row in iter_tests(path):
        if not row.get("within_budget", True):
            if row["seconds"] <= budget:
                raise ValueError(f"bad deadline label in {path}")
            continue
        tested += 1
        if row["test"] != tested or not 0 <= row["seconds"] <= budget:
            raise ValueError(f"bad test counting or clock in {path}")
        for goal in row["bins"]:
            first.setdefault(goal, row)
        seen.update(row["bins"])
        counts = profile[row["origin"]]
        counts["sequences"] += 1
        counts["operations"] += len(row["operations"])
        achieved = set(row["bins"]) & goals
        for goal in achieved:
            counts[goal] += 1
        counts["any_selected"] += int(bool(achieved))
        if len(seen) != row["coverage_after"]:
            raise ValueError(f"incorrect cumulative coverage in {path}")
    if tested != result["tests"] or set(result["bins"]) != seen or first != result["first_hits"]:
        raise ValueError(f"raw and summary files disagree in {path}")
    return profile


def iter_tests(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def median_range(values):
    return [median(values), min(values), max(values)] if values else None


def load(root, budget):
    run_index = json.loads((root / "runs.json").read_text())
    rows = []
    model_rows = []
    profiles = []
    for entry in run_index:
        directory = root / entry["path"]
        data = json.loads((directory / "result.json").read_text())
        goals = dict.fromkeys((*VISIBLE[entry["dut"]], *DIFFICULT[entry["dut"]]))
        profile = audit_log(directory / "tests.jsonl.gz", data, budget, goals.keys())
        if entry["variant"] == "reference":
            for origin, counts in profile.items():
                profiles.append({**entry, "origin": origin, **counts,
                                 "goal_counts": {goal: counts[goal] for goal in goals}})
        hits = data["first_hits"]
        total = data["coverage_total"]
        auc = sum(max(0., budget - h["seconds"]) for h in hits.values()) / (budget * total)
        call_time = sum(c["total_seconds"] for c in data["model_calls"])
        outcomes = Counter(d["status"] for c in data["model_calls"] for d in c["decisions"])
        fault = data["first_failure"]
        row = {
            **entry, "tests": data["tests"], "coverage": len(hits), "possible": total,
            "auc": auc, "retained": data["retained"], "hit_fault": bool(fault),
            "fault_time": fault["seconds"] if fault else None,
            "model_seconds": call_time, "calls": len(data["model_calls"]),
            "input_tokens": sum(c.get("response", {}).get("usage", {}).get("prompt_tokens", 0) for c in data["model_calls"]),
            "output_tokens": sum(c.get("response", {}).get("usage", {}).get("completion_tokens", 0) for c in data["model_calls"]),
            "call_errors": sum("error" in c for c in data["model_calls"]),
            "feedback_calls": sum(c["stage"] == "llm_feedback" for c in data["model_calls"]),
            "model_valid": outcomes["valid"], "model_duplicate": outcomes["duplicate"],
            "model_invalid": outcomes["invalid"],
            "model_first_hits": sum(h["origin"].startswith("llm_") for h in hits.values()),
            "first_hits": hits, "failure": fault,
            "host_elapsed_seconds": data["host_elapsed_seconds"],
            "runtime_seconds": data["elapsed_seconds"],
        }
        rows.append(row)
        for c in data["model_calls"]:
            d = Counter(o["status"] for o in c["decisions"])
            response = c.get("response", {})
            model_rows.append({
                **entry, "stage": c["stage"], "targets": " ".join(c["targets"]),
                "inference_seconds": c.get("inference_seconds"), "total_seconds": c["total_seconds"],
                "model": response.get("model", c["request"]["model"]), "prompt_version": c["prompt_version"],
                "prompt_tokens": response.get("usage", {}).get("prompt_tokens"),
                "completion_tokens": response.get("usage", {}).get("completion_tokens"),
                "provider_charge_usd": c.get("provider_charge_usd"),
                "valid": d["valid"], "invalid": d["invalid"], "duplicate": d["duplicate"], "error": c.get("error"),
            })
    return rows, model_rows, profiles


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        if rows:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def groups(rows):
    pairs = defaultdict(list)
    for r in rows:
        pairs[r["dut"], r["variant"], r["arm"]].append(r)
    return pairs


def summarize(rows, budget):
    report = {"budget_seconds": budget, "runs": len(rows), "by_dut": {}}
    data = groups(rows)
    for name in DIFFICULT:
        if (name, "reference", "random") not in data:
            continue
        by_arm = report["by_dut"][name] = {}
        baselines = {r["seed"]: r for r in data[name, "reference", "guided"]}
        for arm in ARMS:
            rs = data[name, "reference", arm]
            fs = data[name, "fault", arm]
            by_arm[arm] = {
                "n": len(rs),
                "coverage_median_min_max": median_range([r["coverage"] for r in rs]),
                "coverage_total": rs[0]["possible"],
                "auc_median_min_max": median_range([r["auc"] for r in rs]),
                "auc_delta_from_guided_median_min_max": median_range([r["auc"] - baselines[r["seed"]]["auc"] for r in rs]),
                "tests_median_min_max": median_range([r["tests"] for r in rs]),
                "retained_median_min_max": median_range([r["retained"] for r in rs]),
                "model_seconds_median_min_max": median_range([r["model_seconds"] for r in rs]),
                "model_totals": {key: sum(r[key] for r in rs) for key in (
                    "calls", "feedback_calls", "model_valid", "model_duplicate", "model_invalid", "call_errors",
                    "input_tokens", "output_tokens", "model_first_hits",
                )},
                "fault_detected": sum(r["hit_fault"] for r in fs),
                "fault_runs": len(fs),
                "fault_latency_median_min_max": median_range([r["fault_time"] for r in fs if r["hit_fault"]]),
                "difficult": {
                    goal: {
                        "hits": sum(goal in r["first_hits"] for r in rs),
                        "seconds_median_min_max": median_range(
                            [r["first_hits"][goal]["seconds"] for r in rs if goal in r["first_hits"]]),
                    } for goal in DIFFICULT[name]
                },
            }
    return report


def figures(rows, budget, directory):
    directory.mkdir(exist_ok=True)
    grouped = groups(rows)
    names = list(DIFFICULT)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

    def setup(height=3.3):
        return plt.subplots(1, len(names), figsize=(8.7, height), layout="constrained", squeeze=False)

    def save(figure, name):
        figure.savefig(directory / f"{name}.png", dpi=210)
        plt.close(figure)

    fig, axes = setup()
    times = np.linspace(0, budget, 301)
    for dut, ax in zip(names, axes[0]):
        for arm, label, color in zip(ARMS, LABELS, COLORS):
            runs = grouped[dut, "reference", arm]
            curves = np.array([np.searchsorted(sorted(h["seconds"] for h in r["first_hits"].values()),
                              times, side="right") / r["possible"] * 100 for r in runs])
            ax.plot(times, np.median(curves, axis=0), color=color, label=label)
            ax.fill_between(times, curves.min(axis=0), curves.max(axis=0), color=color, alpha=.09)
        ax.set(title=dut.upper(), xlabel="Elapsed time (s)", xlim=(0, budget), ylim=(0, 103))
        ax.grid(axis="y", alpha=.18)
    axes[0, 0].set_ylabel("Functional coverage (%)")
    axes[0, 1].legend(loc="lower right", fontsize=8, frameon=False)
    save(fig, "coverage_time")

    fig, axes = setup()
    for dut, ax in zip(names, axes[0]):
        for i, (arm, color) in enumerate(zip(ARMS, COLORS)):
            ys = [r["coverage"] for r in grouped[dut, "reference", arm]]
            ax.scatter(i + np.linspace(-.13, .13, len(ys)), ys, color=color)
            ax.hlines(median(ys), i-.26, i+.26, color=color, linewidth=2)
        total = grouped[dut, "reference", "random"][0]["possible"]
        ax.set(title=f"{dut.upper()} · {total} possible bins", ylabel="Final bin count")
        ax.set_xticks(range(len(ARMS)), LABELS, rotation=15)
        ax.set_ylim(0, total + .8)
        ax.set_yticks(sorted({*range(0, total, 4), total}))
        ax.grid(axis="y", alpha=.18)
    save(fig, "final_coverage")

    fig, axes = setup(4.0)
    for dut, ax in zip(names, axes[0]):
        for goal_pos, goal in enumerate(DIFFICULT[dut]):
            for index, (arm, color) in enumerate(zip(ARMS, COLORS)):
                for position, run in enumerate(grouped[dut, "reference", arm]):
                    event = run["first_hits"].get(goal)
                    y = goal_pos + (index-1.5)*.155 + (position-2)*.021
                    ax.scatter(event["seconds"] if event else budget, y, color=color,
                               marker="o" if event else "x", s=19)
        ax.set(title=dut.upper(), xlabel="Time to first hit (s)", xlim=(-.25, budget+.45))
        ax.set_yticks(range(3), [DISPLAY[g] for g in DIFFICULT[dut]], fontsize=8)
        ax.invert_yaxis()
        ax.grid(axis="x", alpha=.18)
    legend = [Line2D([], [], marker="o", color=color, linestyle="None", markersize=4, label=label)
              for label, color in zip(LABELS, COLORS)]
    legend.append(Line2D([], [], marker="x", color="#444444", linestyle="None", markersize=4,
                         label="Not reached by deadline"))
    fig.legend(handles=legend, loc="outside lower center", ncol=3, fontsize=8, frameon=False)
    save(fig, "difficult_bins")

    fig, axes = setup()
    for dut, ax in zip(names, axes[0]):
        for i, (arm, color) in enumerate(zip(ARMS, COLORS)):
            fs = grouped[dut, "fault", arm]
            for offset, row in zip(np.linspace(-.12, .12, len(fs)), fs):
                ax.scatter(i+offset, row["fault_time"] if row["hit_fault"] else budget, color=color,
                           marker="o" if row["hit_fault"] else "x")
            hits = sum(r["hit_fault"] for r in fs)
            ax.text(i, .95, f"{hits}/{len(fs)}", transform=ax.get_xaxis_transform(), ha="center", va="top")
        ax.set(title=dut.upper(), ylabel="Time to first detection (s)", ylim=(0, budget * 1.07))
        ax.set_xticks(range(4), LABELS, rotation=15)
        ax.grid(axis="y", alpha=.18)
    save(fig, "fault_detection")

    fig, axes = setup()
    for dut, ax in zip(names, axes[0]):
        baseline = {r["seed"]: r["auc"] for r in grouped[dut, "reference", "guided"]}
        for arm, label, color in zip(ARMS[2:], LABELS[2:], COLORS[2:]):
            rs = grouped[dut, "reference", arm]
            ax.scatter([r["model_seconds"] for r in rs], [100*(r["auc"]-baseline[r["seed"]]) for r in rs],
                       color=color, label=label)
        ax.axhline(0, color="#999999", linewidth=.9)
        ax.set(title=dut.upper(), xlabel="Model call time (s)", ylabel="Paired AUC change (points)")
        ax.grid(axis="y", alpha=.18)
    axes[0, 1].legend(frameon=False, fontsize=8)
    save(fig, "model_overhead")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    p = args.results
    manifest = json.loads((p / "manifest.json").read_text())
    budget = manifest["configuration"]["budget_seconds"]
    rows, calls, profiles = load(p, budget)
    summary = summarize(rows, budget)
    write_json(p / "analysis.json", summary)
    write_json(p / "sequence_profiles.json", profiles)
    write_csv(p / "trials.csv", [{k: v for k, v in r.items() if k not in ("first_hits", "failure")} for r in rows])
    write_csv(p / "model_calls.csv", calls)
    write_csv(p / "first_hits.csv", [{
        "dut": r["dut"], "variant": r["variant"], "seed": r["seed"], "arm": r["arm"],
        "goal": name, "seconds": hit["seconds"], "test": hit["test"], "origin": hit["origin"],
    } for r in rows for name, hit in r["first_hits"].items()])
    figures(rows, budget, p / "figures")
    print(f"Audited {len(rows)} raw logs and exported five figures.")


if __name__ == "__main__":
    main()
