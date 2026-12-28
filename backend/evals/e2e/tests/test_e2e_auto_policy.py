"""The engine's merge policy is a parameter of the e2e config (#673).

Under ``human`` (the default) an approval leaves the PR for a person; under
``auto`` the engine merges when its deterministic gates pass. The world must
let those gates pass for a trusted trigger, otherwise ``auto`` would hold
every PR for a reason that has nothing to do with the policy.
"""

import asyncio
import json
import sys

import pytest

from evals.e2e import run, runner
from evals.e2e.policies import ScriptedTransport, oracle_pipeline
from evals.e2e.taskset import load_e2e_tasks

ITEM = load_e2e_tasks(["cachetools_lru_read"])[0]


def _run_task(tmp_path, **kwargs):
    return asyncio.run(
        runner.run_pipeline_task(
            ITEM,
            transport=ScriptedTransport(oracle_pipeline(ITEM)),
            root=tmp_path,
            **kwargs,
        )
    )


def test_make_config_merge_policy(tmp_path):
    assert runner.make_config(tmp_path).merge_policy == "human"
    assert runner.make_config(tmp_path, merge_policy="auto").merge_policy == "auto"


def test_oracle_pipeline_merges_under_auto(tmp_path):
    record = _run_task(tmp_path, merge_policy="auto")
    assert record["error"] is None and record["resolved"] is True
    assert record["merged"] is True
    assert record["held"] is False
    assert any("trusted trigger" in str(r) for r in record["merge_reasons"])


def test_human_policy_still_holds(tmp_path):
    record = _run_task(tmp_path)
    assert record["error"] is None and record["resolved"] is True
    assert record["merged"] is False
    assert record["held"] is True


def test_cli_merge_policy_flag(tmp_path, monkeypatch):
    monkeypatch.setenv("VERIFY_PYTHON", sys.executable)
    out = tmp_path / "auto.json"
    code = run.main(
        [
            "--mode", "oracle", "--suite", "pipeline",
            "--tasks", "cachetools_lru_read", "--merge-policy", "auto",
            "--out", str(out), "--jobs", "1",
        ]
    )  # fmt: skip
    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["metadata"]["engine"]["merge_policy"] == "auto"
    assert [r["merged"] for r in report["pipeline"]["runs"]] == [True]
