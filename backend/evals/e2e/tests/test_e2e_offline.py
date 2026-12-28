"""The e2e harness is offline except for the model: a whole engine run (and a
Reviewer case) makes no network connection beyond loopback.

The guard covers this process, where the engine, the fakes and the
scripted model run. Verification and hidden tests run pytest in child
processes, which it does not see; their code is the task's own.
"""

import asyncio
import socket

import pytest

from evals.e2e.policies import ScriptedTransport, oracle_pipeline, oracle_reviewer
from evals.e2e.runner import run_pipeline_task, run_review_case
from evals.e2e.taskset import load_e2e_tasks, load_review_cases

ITEM = load_e2e_tasks(["inflection_ordinal_teens"])[0]
[CASE] = load_review_cases(["bad_ordinal_partial_teens"])


def test_the_guard_refuses_an_external_connection(no_network):
    with pytest.raises(OSError, match="offline eval"):
        socket.create_connection(("api.groq.com", 443), timeout=1)
    assert no_network and no_network[0][1] == "api.groq.com"


def test_an_oracle_engine_run_makes_no_external_connection(no_network, tmp_path):
    record = asyncio.run(
        run_pipeline_task(
            ITEM,
            transport=ScriptedTransport(oracle_pipeline(ITEM)),
            root=tmp_path,
        )
    )
    assert record["error"] is None and record["resolved"] is True
    assert no_network == []


def test_a_reviewer_case_makes_no_external_connection(no_network, tmp_path):
    record = asyncio.run(
        run_review_case(
            ITEM,
            CASE,
            transport=ScriptedTransport(oracle_reviewer(CASE)),
            root=tmp_path,
        )
    )
    assert record["error"] is None and record["verdict"] == "reject"
    assert no_network == []
