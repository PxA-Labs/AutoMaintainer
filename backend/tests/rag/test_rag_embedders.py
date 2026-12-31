"""Embedders: the deterministic, offline HashingEmbedder (#526)."""

import math

from automaintainer._runtime.retrieval import (
    EMBEDDING_DIMENSIONS,
    Embedder,
    HashingEmbedder,
)


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


# --------------------------------------------------------------------------
# HashingEmbedder
# --------------------------------------------------------------------------


def test_hashing_embedder_is_deterministic_normalised_and_768_wide():
    e = HashingEmbedder()
    assert isinstance(e, Embedder)
    (a,) = e.embed_documents(["def add_task(self, priority): pass"])
    assert a == e.embed_documents(["def add_task(self, priority): pass"])[0]
    assert len(a) == EMBEDDING_DIMENSIONS
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0)


def test_hashing_embedder_ranks_shared_identifiers_higher():
    e = HashingEmbedder()
    query = e.embed_query("re-adding a task to the priority queue keeps a stale entry")
    near, far = e.embed_documents(
        [
            "class PriorityQueue:\n    def add(self, task, priority): ...",
            "def parse_int_list(range_string, delim=','): ...",
        ]
    )
    assert _cos(query, near) > _cos(query, far)


def test_hashing_embedder_splits_camel_and_snake_case():
    e = HashingEmbedder()
    q = e.embed_query("priority queue")
    assert _cos(q, e.embed_query("PriorityQueue")) > 0.5
    assert _cos(q, e.embed_query("priority_queue")) > 0.5


def test_hashing_embedder_handles_empty_text():
    (v,) = HashingEmbedder().embed_documents([""])
    assert len(v) == EMBEDDING_DIMENSIONS and any(v)
