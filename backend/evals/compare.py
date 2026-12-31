"""Paired comparison of two eval result files (e.g. two prompt versions).

Usage (from backend/)::

    python -m evals.compare before.json after.json

Both runs must cover the same tasks with the same task contents
(``taskset_hash``); otherwise the comparison is refused, because a different
task mix changes the rate without any change in the agent. Each task is a
pair (resolved in A?, resolved in B?). Only the discordant pairs carry
information about the difference, which the exact McNemar test evaluates.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .stats import (
    discordant_odds_ratio,
    mcnemar_exact_p,
    risk_difference,
    wilson_interval,
)

# Settings that must match for the difference to be attributable to the
# change under test. A mismatch is reported, not fatal.
_CONTROLLED = ("mode", "model", "temperature", "seed", "timeout_s")
_ENGINE = ("merge_policy", "reviewer_backend")
_E2E_NOTE = (
    "A task is resolved in an arm on a strict majority of its repeats, so a tie "
    "(for example 1 of 2) counts as unresolved. "
    "n is small; a p-value of 0.05 or more is not evidence of no difference, "
    "and no significance is claimed (docs/EVALS.md)."
)


class ComparisonError(ValueError):
    pass


def _kind(report: dict) -> str:
    if report.get("tasks") is not None:
        return "implementer"
    if (report.get("pipeline") or {}).get("runs") is not None:
        return "e2e"
    raise ComparisonError("not an Implementer report and not an e2e pipeline report")


def _e2e_arm(report: dict) -> tuple:
    """(runs, {task id: [resolved per repeat]})."""
    runs = report["pipeline"]["runs"]
    by_task: dict = {}
    for r in runs:
        by_task.setdefault(r["id"], []).append(bool(r["resolved"]))
    return runs, by_task


def _cost_per_resolved(runs: list) -> float | None:
    costs = [r.get("cost_usd") for r in runs]
    resolved = sum(1 for r in runs if r["resolved"])
    if not resolved or any(c is None for c in costs):
        return None
    return round(sum(costs) / resolved, 6)


def _uncontrolled(meta_a: dict, meta_b: dict) -> dict:
    flat = [
        {
            **{k: m.get(k) for k in _CONTROLLED},
            **{f"engine.{k}": (m.get("engine") or {}).get(k) for k in _ENGINE},
        }
        for m in (meta_a, meta_b)
    ]
    return {k: [flat[0][k], flat[1][k]] for k in flat[0] if flat[0][k] != flat[1][k]}


def _compare_e2e(a: dict, b: dict) -> dict:
    (runs_a, by_a), (runs_b, by_b) = _e2e_arm(a), _e2e_arm(b)
    if not runs_a or not runs_b:
        raise ComparisonError("an e2e report has no pipeline runs")
    errored = sorted({r["id"] for r in runs_a + runs_b if r.get("error")})
    if errored:
        raise ComparisonError(f"runs contain harness errors for {errored}")
    if {t: len(v) for t, v in by_a.items()} != {t: len(v) for t, v in by_b.items()}:
        raise ComparisonError("the reports differ in task ids or repeats per task")
    # A task is resolved in an arm when a strict majority of its repeats are,
    # which gives one independent pair per task for McNemar.
    res_a = {t: sum(v) * 2 > len(v) for t, v in by_a.items()}
    res_b = {t: sum(v) * 2 > len(v) for t, v in by_b.items()}
    only_a = sorted(t for t in res_a if res_a[t] and not res_b[t])
    only_b = sorted(t for t in res_a if res_b[t] and not res_a[t])
    n = len(res_a)
    k_a, k_b = sum(res_a.values()), sum(res_b.values())

    def arm(k, runs):
        return {
            "resolved": k,
            "ci95": [round(x, 4) for x in wilson_interval(k, n)],
            "pooled_run_rate": round(sum(r["resolved"] for r in runs) / len(runs), 4),
            "cost_per_resolved_run_usd": _cost_per_resolved(runs),
        }

    ratio = discordant_odds_ratio(len(only_a), len(only_b))
    return {
        "n": n,
        "a": arm(k_a, runs_a),
        "b": arm(k_b, runs_b),
        "risk_difference": round(risk_difference(k_a, k_b, n), 4),
        "only_a_resolved": only_a,
        "only_b_resolved": only_b,
        "discordant": {"only_a": len(only_a), "only_b": len(only_b)},
        "discordant_odds_ratio": None if ratio is None else round(ratio, 4),
        "mcnemar_exact_p": round(mcnemar_exact_p(len(only_a), len(only_b)), 4),
        "uncontrolled_settings": _uncontrolled(a["metadata"], b["metadata"]),
        "note": _E2E_NOTE,
    }


def compare(a: dict, b: dict) -> dict:
    meta_a, meta_b = a["metadata"], b["metadata"]
    if meta_a["taskset_hash"] != meta_b["taskset_hash"]:
        raise ComparisonError(
            "results were produced on different task sets "
            f"({meta_a['taskset_hash']} vs {meta_b['taskset_hash']}); "
            "re-run both on the same tasks"
        )
    kinds = {_kind(a), _kind(b)}
    if len(kinds) > 1:
        raise ComparisonError("cannot compare an Implementer report with an e2e report")
    if kinds == {"e2e"}:
        return _compare_e2e(a, b)
    res_a = {r["task_id"]: bool(r["resolved"]) for r in a["tasks"]}
    res_b = {r["task_id"]: bool(r["resolved"]) for r in b["tasks"]}
    errored = sorted(r["task_id"] for r in a["tasks"] + b["tasks"] if r.get("error"))
    if errored:
        raise ComparisonError(f"runs contain harness errors for {errored}")

    only_a = sorted(t for t in res_a if res_a[t] and not res_b[t])
    only_b = sorted(t for t in res_a if res_b[t] and not res_a[t])
    n = len(res_a)
    k_a, k_b = sum(res_a.values()), sum(res_b.values())
    return {
        "n": n,
        "a": {"resolved": k_a, "ci95": [round(x, 4) for x in wilson_interval(k_a, n)]},
        "b": {"resolved": k_b, "ci95": [round(x, 4) for x in wilson_interval(k_b, n)]},
        "difference": round((k_b - k_a) / n, 4) if n else None,
        "only_a_resolved": only_a,
        "only_b_resolved": only_b,
        "mcnemar_exact_p": round(mcnemar_exact_p(len(only_a), len(only_b)), 4),
        "uncontrolled_settings": _uncontrolled(meta_a, meta_b),
        "prompt_versions": [meta_a.get("prompt_version"), meta_b.get("prompt_version")],
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.compare", description=__doc__)
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    args = p.parse_args(argv)
    a = json.loads(args.a.read_text(encoding="utf-8"))
    b = json.loads(args.b.read_text(encoding="utf-8"))
    try:
        report = compare(a, b)
    except ComparisonError as e:
        print(f"cannot compare: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
