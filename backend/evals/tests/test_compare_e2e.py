"""compare.py on two end-to-end reports (#673).

All expected values are computed by hand from the synthetic reports below.
Six tasks, three repeats per arm. A task counts as resolved in an arm when
it is resolved in a strict majority (2 of 3) of its repeats.

    task  A resolved/3  B resolved/3   A  B
    t1         3            0          Y  N   only A
    t2         3            3          Y  Y
    t3         2            3          Y  Y
    t4         0            3          N  Y   only B
    t5         1            2          N  Y   only B
    t6         0            3          N  Y   only B

A resolves 3 tasks, B resolves 5. Discordant: b = 1 (only A), c = 3 (only B).
mcnemar_exact_p(1, 3) = 2 * (1 + 4) / 16 = 0.625. Risk difference (5-3)/6.
Odds ratio of discordant pairs c/b = 3.0. Pooled runs: A 9/18, B 14/18.
Cost: every A run costs 0.01 and every B run 0.02 (USD), so cost per resolved
run is 0.18 / 9 = 0.02 and 0.36 / 14.
"""

import copy
import json

import pytest

from evals import compare
from evals.stats import wilson_interval

A_COUNTS = {"t1": 3, "t2": 3, "t3": 2, "t4": 0, "t5": 1, "t6": 0}
B_COUNTS = {"t1": 0, "t2": 3, "t3": 3, "t4": 3, "t5": 2, "t6": 3}


def _report(counts, cost=0.01, merge_policy="human", repeats=3, **meta):
    runs = []
    for task_id, resolved in counts.items():
        for repeat in range(repeats):
            runs.append(
                {
                    "kind": "pipeline",
                    "id": task_id,
                    "repeat": repeat,
                    "resolved": repeat < resolved,
                    "cost_usd": cost,
                    "error": None,
                }
            )
    metadata = {
        "mode": "live",
        "suite": "pipeline",
        "model": "m",
        "repeats": repeats,
        "task_ids": sorted(counts),
        "taskset_hash": "h1",
        "engine": {"merge_policy": merge_policy, "reviewer_backend": "langgraph"},
    }
    metadata.update(meta)
    return {"metadata": metadata, "pipeline": {"summary": {}, "runs": runs}}


def test_compare_e2e_reports():
    out = compare.compare(_report(A_COUNTS), _report(B_COUNTS, cost=0.02))
    assert out["n"] == 6
    assert out["a"]["resolved"] == 3 and out["b"]["resolved"] == 5
    assert out["a"]["ci95"] == [round(x, 4) for x in wilson_interval(3, 6)]
    assert out["b"]["ci95"] == [round(x, 4) for x in wilson_interval(5, 6)]
    assert out["a"]["pooled_run_rate"] == pytest.approx(0.5)
    assert out["b"]["pooled_run_rate"] == pytest.approx(14 / 18, abs=1e-4)
    assert out["only_a_resolved"] == ["t1"]
    assert out["only_b_resolved"] == ["t4", "t5", "t6"]
    assert out["discordant"] == {"only_a": 1, "only_b": 3}
    assert out["mcnemar_exact_p"] == pytest.approx(0.625)
    assert out["risk_difference"] == pytest.approx(2 / 6, abs=1e-4)
    assert out["discordant_odds_ratio"] == pytest.approx(3.0)
    assert out["a"]["cost_per_resolved_run_usd"] == pytest.approx(0.02, abs=1e-6)
    assert out["b"]["cost_per_resolved_run_usd"] == pytest.approx(0.36 / 14, abs=1e-6)
    note = out["note"].lower()
    assert "small" in note and "no difference" in note
    assert out["uncontrolled_settings"] == {}


def test_compare_e2e_reports_the_merge_policy_difference():
    out = compare.compare(_report(A_COUNTS), _report(B_COUNTS, merge_policy="auto"))
    assert out["uncontrolled_settings"]["engine.merge_policy"] == ["human", "auto"]


def test_cost_per_resolved_is_none_when_a_cost_is_missing_or_nothing_resolved():
    a = _report(A_COUNTS)
    a["pipeline"]["runs"][0]["cost_usd"] = None
    out = compare.compare(a, _report(B_COUNTS))
    assert out["a"]["cost_per_resolved_run_usd"] is None
    none_resolved = _report({t: 0 for t in A_COUNTS})
    out = compare.compare(none_resolved, _report(B_COUNTS))
    assert out["a"]["cost_per_resolved_run_usd"] is None


def test_odds_ratio_is_none_without_only_a_tasks():
    a = _report({"t1": 0, "t2": 0})
    b = _report({"t1": 3, "t2": 3})
    out = compare.compare(a, b)
    assert out["discordant_odds_ratio"] is None
    assert out["discordant"] == {"only_a": 0, "only_b": 2}


def test_compare_e2e_refusals():
    good = _report(A_COUNTS)
    other_hash = _report(B_COUNTS, taskset_hash="h2")
    with pytest.raises(compare.ComparisonError):
        compare.compare(good, other_hash)

    implementer = {
        "metadata": {"taskset_hash": "h1"},
        "tasks": [{"task_id": "t1", "resolved": True, "error": None}],
    }
    with pytest.raises(compare.ComparisonError):
        compare.compare(implementer, good)
    with pytest.raises(compare.ComparisonError):
        compare.compare(good, implementer)

    errored = copy.deepcopy(_report(B_COUNTS))
    errored["pipeline"]["runs"][0]["error"] = "RuntimeError: boom"
    with pytest.raises(compare.ComparisonError):
        compare.compare(good, errored)

    with pytest.raises(compare.ComparisonError):
        compare.compare(good, _report(B_COUNTS, repeats=2))

    fewer = _report({k: v for k, v in B_COUNTS.items() if k != "t6"})
    with pytest.raises(compare.ComparisonError):
        compare.compare(good, fewer)


def test_compare_cli_e2e(tmp_path, capsys):
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(_report(A_COUNTS)), encoding="utf-8")
    pb.write_text(json.dumps(_report(B_COUNTS)), encoding="utf-8")
    assert compare.main([str(pa), str(pb)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["mcnemar_exact_p"] == pytest.approx(0.625)


def test_compare_cli_refuses_with_exit_2(tmp_path, capsys):
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(_report(A_COUNTS)), encoding="utf-8")
    pb.write_text(json.dumps(_report(B_COUNTS, taskset_hash="h2")), encoding="utf-8")
    assert compare.main([str(pa), str(pb)]) == 2
    assert "cannot compare" in capsys.readouterr().err


def test_compare_refuses_an_arm_with_no_runs():
    empty = _report(A_COUNTS)
    empty["pipeline"]["runs"] = []
    with pytest.raises(compare.ComparisonError, match="no pipeline runs"):
        compare.compare(empty, _report(B_COUNTS))
