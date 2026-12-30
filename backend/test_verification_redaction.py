"""Known-prefix secret scrubbing (#701) and the shared output-tail helper (#700)."""

import pytest

import agents
import verification

CUT = verification.PR_OUTPUT_TAIL_CHARS

SECRETS = [
    "gh" + "p_" + "a" * 36,
    "gh" + "s_" + "b" * 36,
    "github" + "_pat_" + "c" * 40,
    "AK" + "IA" + "A" * 16,
    "AS" + "IA" + "B" * 16,
    "sk" + "-ant-" + "d" * 30,
    "sk" + "-proj-" + "e" * 30,
    "gs" + "k_" + "f" * 30,
    "xo" + "xb-" + "1" * 20,
    "AI" + "za" + "g" * 35,
    "sk" + "_live_" + "h" * 30,
    "rk" + "_live_" + "i" * 30,
    "gh" + "p_" + "a" * 300,
    "github" + "_pat_" + "c" * 300,
]


@pytest.mark.parametrize("secret", SECRETS)
def test_known_prefix_secrets_are_masked(secret):
    out = agents._redact_credentials(f"before {secret} after\n", None)
    assert secret not in out and "***" in out
    assert out.startswith("before ") and out.endswith(" after\n")
    # no 8-character fragment of the secret may survive (long runs included)
    assert not any(secret[i : i + 8] in out for i in range(len(secret) - 7))


def test_pem_private_key_block_is_masked():
    begin = "-----BEGIN " + "RSA PRIVATE KEY-----"
    end = "-----END " + "RSA PRIVATE KEY-----"
    full = f"head\n{begin}\nAAAAbody1AAAAAAAAAAAA\nAAAAbody2AAAAAAAAAAAA\n{end}\ntail"
    out = agents._redact_credentials(full, None)
    assert "body1" not in out and "body2" not in out and "***" in out
    assert out.startswith("head\n") and out.endswith("tail")
    open_ended = agents._redact_credentials(
        f"head\n{begin}\nAAAAbody3AAAAAAAAAAAA\n", None
    )
    assert "body3" not in open_ended and open_ended.startswith("head\n")
    # a header on an assert line must not swallow the rest of the output
    assert_line = (
        '>       assert pem.startswith("'
        + begin
        + '")\nE       AssertionError: assert False\n'
        + "tests/test_keys.py:12: AssertionError\n1 failed"
    )
    kept = agents._redact_credentials(assert_line, None)
    assert "AssertionError: assert False" in kept and "1 failed" in kept


def test_unterminated_pem_keeps_failure_lines():
    begin = "-----BEGIN " + "PRIVATE KEY-----"
    for tail in ("FAILED tests/x.py::test_x", "Error: boom"):
        text = f"{begin}\n{tail}\nok"
        assert agents._redact_known_secrets(text) == f"***\n{tail}\nok"
    # Short base64-like lines right after BEGIN may be key data: masked.
    assert agents._redact_known_secrets(f"{begin}\nabc\nAB==\n\nFAILED x") == (
        "***\nFAILED x"
    )


B64 = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"


@pytest.mark.parametrize("terminated", [True, False])
def test_pem_with_runner_prefix_is_masked(terminated):
    begin = "-----BEGIN " + "PRIVATE KEY-----"
    end = "-----END " + "PRIVATE KEY-----"
    lines = [
        f"E   {begin}",
        f"E   {B64}",
        "E   AB==",
        f"E   {end}" if terminated else "",
    ]
    text = "\n".join(lines) + "\nFAILED tests/x.py::test_x"
    out = agents._redact_known_secrets(text)
    assert B64 not in out and "AB==" not in out
    assert out == "E   ***\nFAILED tests/x.py::test_x"


@pytest.mark.parametrize("terminated", [True, False])
def test_pem_with_escaped_newlines_is_masked(terminated):
    begin = "-----BEGIN " + "PRIVATE KEY-----"
    end = "-----END " + "PRIVATE KEY-----"
    key = begin + "\\n" + B64 + "\\nAB==\\n" + (end if terminated else "")
    out = agents._redact_known_secrets('{"key": "' + key + '"}\nnext')
    assert B64 not in out and "AB==" not in out and out.endswith("\nnext")


def test_repeated_unterminated_pem_begin_is_linear():
    import time

    begin = "-----BEGIN " + "PRIVATE KEY-----"
    text = (begin + "\n") * 4600
    start = time.perf_counter()
    agents._redact_known_secrets(text)
    # A quadratic scan takes many seconds here; linear is milliseconds.
    assert time.perf_counter() - start < 2


def test_hashes_and_ordinary_words_are_not_masked():
    text = (
        "a" * 40
        + " "
        + "0123456789abcdef" * 4
        + " task-runner risk-free disk-usage ask_live sk-short\n"
    )
    assert agents._redact_credentials(text, None) == text


@pytest.mark.parametrize("secret", SECRETS[:3])
def test_secret_straddling_the_tail_cut_is_masked(secret):
    k = 10
    output = "x" * (5000 - k) + secret + "y" * (CUT - k)
    redacted = agents._redact_credentials(output, None)
    v = {"status": "failed", "output_tail": redacted, "summary": "s"}
    prompts = [
        agents._verification_review_section(v),
        agents._implementer_verification_section(v, "calc.py"),
    ]
    for prompt in prompts:
        for i in range(len(secret) - 7):
            assert secret[i : i + 8] not in prompt


def test_output_tail_helper():
    cut_label = "Output (last lines only):"
    assert agents._output_tail({"output_tail": "abc"}) == ("abc", "Output:")
    long = "z" * (CUT + 5)
    assert agents._output_tail({"output_tail": long}) == ("z" * CUT, cut_label)
    assert agents._output_tail({"output_tail": "abc", "truncated": True}) == (
        "abc",
        cut_label,
    )
    assert agents._output_tail({}) == ("", "Output:")
    for v, marked in (
        ({"status": "failed", "output_tail": "abc"}, False),
        ({"status": "failed", "output_tail": long}, True),
        ({"status": "failed", "output_tail": "abc", "truncated": True}, True),
    ):
        for section in (
            agents._verification_review_section(v),
            agents._implementer_verification_section(v, "calc.py"),
        ):
            assert (" (last lines only):" in section) is marked
