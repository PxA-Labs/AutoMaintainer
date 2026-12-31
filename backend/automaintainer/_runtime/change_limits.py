"""Size and path limits for an agent change, checked before its PR is opened.

A change that exceeds a limit is not refused: the PR is opened (or kept) as a
draft with the ``needs-human`` label and a PR-body section listing the
violations, and the run never auto-merges it under any ``MERGE_POLICY``. The
agent pipeline (``agents.implementer_node``) applies that; this module only
decides.

Limits come from three places, later ones overriding earlier ones:

1. Built-in defaults (``DEFAULT_MAX_FILES``, ``DEFAULT_MAX_LINES``,
   ``DEFAULT_DENYLIST``).
2. Server settings: ``CHANGE_LIMIT_MAX_FILES``, ``CHANGE_LIMIT_MAX_LINES`` and
   ``CHANGE_LIMIT_DENYLIST`` (comma-separated globs that replace the built-in
   denylist).
3. The ``change_limits`` mapping of ``.automaintainer.yml`` **on the base
   branch** (``max_files``, ``max_lines``, ``deny`` adds globs, ``allow``
   exempts globs from the denylist). The caller must read it from the base
   branch, never from the change, so a change cannot relax its own limits.

``HARDLINE`` paths (``.automaintainer.yml``, workflows, CI actions, CODEOWNERS,
release files, secrets) are always denied: neither ``allow`` nor a replaced
denylist can exempt them, because they hold the limits, the verification
command, the pipeline itself or credentials.

Glob syntax: ``*`` and ``?`` do not cross ``/``; ``**`` matches any number of
directories. A pattern without ``/`` matches the file name in any directory
(``Dockerfile*`` matches ``deploy/Dockerfile.prod``); a pattern with ``/`` is
anchored at the repository root. Matching ignores case, so a denylist entry
also covers case variants on case-insensitive checkouts.
"""

from __future__ import annotations

import difflib
import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Optional, Sequence

from automaintainer.context import active_config

logger = logging.getLogger("change_limits")  # legacy name, kept for log filters

CONFIG_FILE = ".automaintainer.yml"
CONFIG_KEY = "change_limits"
NEEDS_HUMAN_LABEL = "needs-human"

# The Implementer rewrites one file per iteration, so these leave room for a
# real fix while flagging a sprawling rewrite.
DEFAULT_MAX_FILES = 10
DEFAULT_MAX_LINES = 500
# Files whose change affects CI, the build, dependencies, secrets, how the
# repository's tests run, or this tool's own configuration.
#
# Test-runner configuration is denied because a change to it can skip or
# short-circuit the tests that verification runs (``addopts``, a conftest
# hook, a ``test`` script) and so turn a failing change into a passing one
# (#480). So are modules that replace the runner, for custom test commands
# that run ``python -m pytest`` from the repository root (``-m`` puts that
# directory first on ``sys.path``, so a root ``pytest.py`` or ``pytest/``
# package runs instead of pytest). npm reads the project ``.npmrc`` (its
# ``script-shell`` decides what runs ``npm test``).
#
# This is a partial guard. Test files are not denied (writing tests is part
# of the agent's job, and the Maintainer sees the verification output
# instead); changing an existing one is held for a human by
# held_test_file_violations (#685). Nor are setup files or other modules the
# tests load (their names are configurable). Denying by name cannot stop a
# root module that shadows something pytest imports, standard library
# included (``argparse.py``, ``inspect.py``); the detected command closes
# that by putting the root last on ``sys.path``
# (verification.PYTEST_LAUNCHER). No default protects a custom
# ``test_command``: a repository that sets one should deny its entry point
# (a script, a Makefile) with ``change_limits.deny``. A repository that
# wants the agent to edit one of these files lists it under
# ``change_limits.allow`` in its base-branch ``.automaintainer.yml``,
# except the ``HARDLINE`` paths below (workflows, ``.env*``, ``*.pem``,
# ``*.key`` and others), which ``allow`` cannot exempt.
DEFAULT_DENYLIST = (
    ".github/workflows/**",
    "Dockerfile*",
    "docker-compose*.yml",
    "docker-compose*.yaml",
    "uv.lock",
    "package-lock.json",
    "poetry.lock",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Pipfile.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    # Dependency manifests: a change adds or swaps what gets installed.
    "requirements*.txt",
    "Pipfile",
    "go.mod",
    "go.sum",
    "Cargo.toml",
    "Gemfile",
    "composer.json",
    ".env*",
    "*.pem",
    "*.key",
    # Test runners and their configuration (Python, then JavaScript). Names
    # without "/" match in any directory, so nested conftest.py files count.
    "conftest.py",
    # pytest >= 9 checks pytest.toml and .pytest.toml before the others.
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "tox.ini",
    "noxfile.py",
    "setup.cfg",
    "pyproject.toml",
    "package.json",
    "jest.config.*",
    "vitest.config.*",
    # Vitest also reads workspace/projects files, and falls back to the test
    # block of vite.config.* when there is no vitest.config.*.
    "vitest.workspace.*",
    "vitest.projects.*",
    "vite.config.*",
    ".mocharc*",
    "karma.conf.*",
    "playwright.config.*",
    # Modules that replace the runner itself when the tests run from the
    # repository root (``python -m pytest``), and npm's project settings.
    # Denied at any depth: a custom test command may run from a subdirectory.
    "pytest.py",
    "**/pytest/**",
    "**/_pytest/**",
    ".npmrc",
    # Read into every later prompt as repository guidance (#687), so an
    # agent edit to them would steer the runs that follow.
    "AGENTS.md",
    "CONTRIBUTING.md",
    CONFIG_FILE,
)
# Denied whatever the denylist or allowlist say.
HARDLINE = (
    CONFIG_FILE,
    ".github/workflows/**",
    ".github/actions/**",
    "CODEOWNERS",
    ".github/release*.yml",
    ".github/release*.yaml",
    ".env*",
    "*.pem",
    "*.key",
)
PROTECTED = HARDLINE

SECTION_START = "<!-- automaintainer:change-limits:start -->"
SECTION_END = "<!-- automaintainer:change-limits:end -->"


class ChangeLimitsConfigError(ValueError):
    """The ``change_limits`` settings of ``.automaintainer.yml`` are unusable."""


@dataclass(frozen=True)
class FileChange:
    path: str
    additions: int = 0
    deletions: int = 0
    # Old path of a rename; checked against the denylist too, so moving a
    # workflow file away counts as touching it.
    previous_path: Optional[str] = None


@dataclass(frozen=True)
class ChangeLimits:
    max_files: int = DEFAULT_MAX_FILES
    max_lines: int = DEFAULT_MAX_LINES
    deny: tuple[str, ...] = DEFAULT_DENYLIST
    allow: tuple[str, ...] = ()


# --- Loading ------------------------------------------------------------------


def _env_positive_int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value <= 0:
        logger.warning("Ignoring invalid %s=%r; using %s", name, raw, default)
        return default
    return value


def default_limits() -> ChangeLimits:
    """Built-in defaults overridden by the CHANGE_LIMIT_* server settings.

    Inside an engine run, by the engine's ``change_max_files``,
    ``change_max_lines`` and ``forbidden_paths`` instead (#186)."""
    config = active_config()
    if config is not None:
        return ChangeLimits(
            max_files=config.change_max_files,
            max_lines=config.change_max_lines,
            deny=(
                DEFAULT_DENYLIST
                if config.forbidden_paths is None
                else config.forbidden_paths
            ),
        )
    deny = DEFAULT_DENYLIST
    raw_deny = os.getenv("CHANGE_LIMIT_DENYLIST")
    if raw_deny is not None and raw_deny.strip():
        deny = tuple(p.strip() for p in raw_deny.split(",") if p.strip())
    return ChangeLimits(
        max_files=_env_positive_int("CHANGE_LIMIT_MAX_FILES", DEFAULT_MAX_FILES),
        max_lines=_env_positive_int("CHANGE_LIMIT_MAX_LINES", DEFAULT_MAX_LINES),
        deny=deny,
    )


def _positive_int(settings: dict, key: str, default: int) -> int:
    value = settings.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ChangeLimitsConfigError(f"{CONFIG_KEY}.{key} must be a positive integer")
    return value


def _globs(settings: dict, key: str) -> tuple[str, ...]:
    value = settings.get(key, [])
    if isinstance(value, str) or not isinstance(value, list):
        raise ChangeLimitsConfigError(f"{CONFIG_KEY}.{key} must be a list of globs")
    if not all(isinstance(p, str) and p.strip() for p in value):
        raise ChangeLimitsConfigError(
            f"{CONFIG_KEY}.{key} entries must be non-empty strings"
        )
    return tuple(p.strip() for p in value)


def limits_from_config(
    config_text: Optional[str], defaults: Optional[ChangeLimits] = None
) -> ChangeLimits:
    """Limits for a repository whose base-branch ``.automaintainer.yml`` has
    ``config_text`` (None when the file does not exist).

    Raises ChangeLimitsConfigError for an unusable file, so the caller can
    fail closed instead of silently applying looser defaults.
    """
    import yaml

    base = defaults or default_limits()
    if config_text is None:
        return base
    try:
        data = yaml.safe_load(config_text)
    except yaml.YAMLError as e:
        raise ChangeLimitsConfigError(f"{CONFIG_FILE} is not valid YAML: {e}") from e
    if data is None:
        return base
    if not isinstance(data, dict):
        raise ChangeLimitsConfigError(f"{CONFIG_FILE} must be a mapping")
    settings = data.get(CONFIG_KEY)
    if settings is None:
        return base
    if not isinstance(settings, dict):
        raise ChangeLimitsConfigError(f"{CONFIG_KEY} must be a mapping")
    return ChangeLimits(
        max_files=_positive_int(settings, "max_files", base.max_files),
        max_lines=_positive_int(settings, "max_lines", base.max_lines),
        deny=base.deny + _globs(settings, "deny"),
        allow=base.allow + _globs(settings, "allow"),
    )


# --- Matching -----------------------------------------------------------------


@lru_cache(maxsize=256)
def _glob_regex(pattern: str) -> re.Pattern:
    pattern = pattern.strip().lstrip("/")
    if pattern.endswith("/"):  # gitignore-style "vendor/" means everything under it
        pattern += "**"
    parts = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            parts.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            parts.append(".*")
            i += 2
        elif pattern[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(parts), re.IGNORECASE)


def path_matches(path: str, pattern: str) -> bool:
    """True when the repository-relative ``path`` matches the glob ``pattern``."""
    path = path.replace("\\", "/").lstrip("/")
    if "/" not in pattern.strip().lstrip("/"):
        path = path.rsplit("/", 1)[-1]
    return _glob_regex(pattern).fullmatch(path) is not None


def is_hardline(path: str) -> Optional[str]:
    """The HARDLINE glob that ``path`` matches, or None."""
    return next((p for p in HARDLINE if path_matches(path, p)), None)


def denied_by(path: str, limits: ChangeLimits) -> Optional[str]:
    """The denylist glob that ``path`` matches, or None when it is allowed."""
    hardline = is_hardline(path)
    if hardline is not None:
        return hardline
    if any(path_matches(path, p) for p in limits.allow):
        return None
    return next((p for p in limits.deny if path_matches(path, p)), None)


# --- Checking -----------------------------------------------------------------


def count_line_changes(old: str, new: str) -> tuple[int, int]:
    """(added, removed) lines between two versions of a file, as a unified
    diff would count them."""
    added = removed = 0
    matcher = difflib.SequenceMatcher(
        None, old.splitlines(), new.splitlines(), autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


# `**/test/**` is the Node/Go/Ruby-minitest layout and also covers Maven/Gradle
# `src/test/**`; it holds fixtures under test/ too, which is deliberate (a hold
# is a draft needs-human PR, not a refusal). `spec/**` is not listed because
# spec/ often holds API specs; RSpec is caught by name, the two helpers play
# conftest's role, and spec/support and spec/factories hold the shared setup
# they load (#708). Snapshots are expected output: rewriting one to match a
# broken change passes the test. Django's tests.py and Go's testdata/ fixtures
# count too.
TEST_FILE_PATTERNS = (
    "test_*.py",
    "*_test.py",
    "conftest.py",
    "**/tests/**",
    "**/__tests__/**",
    "*.test.ts",
    "*.test.js",
    "*.spec.ts",
    "*.spec.js",
    "*.test.tsx",
    "*.test.jsx",
    "*.test.mjs",
    "*.test.cjs",
    "*.test.mts",
    "*.test.cts",
    "*.spec.tsx",
    "*.spec.jsx",
    "*.spec.mjs",
    "*.spec.cjs",
    "*.spec.mts",
    "*.spec.cts",
    "**/test/**",
    "*_test.go",
    "*_spec.rb",
    "spec_helper.rb",
    "rails_helper.rb",
    "**/spec/support/**",
    "**/spec/factories/**",
    "*.snap",
    "**/__snapshots__/**",
    "tests.py",
    "**/testdata/**",
)

_ASSERT_LINE = re.compile(r"^\s*(assert\b|self\.assert\w*\(|expect\()")


def is_test_file(path: str) -> bool:
    return any(path_matches(path, p) for p in TEST_FILE_PATTERNS)


def held_test_file_violations(path: str, old: Optional[str], new: str) -> list[str]:
    """A violation when ``new`` changes or deletes an existing test file.

    ``old`` is the base copy: None means the file is absent on the base
    branch (a new file, allowed); "" means an existing empty file (held).
    The count of assertion lines removed only enriches the message.
    """
    if old is None or old == new or not is_test_file(path):
        return []
    old_lines, new_lines = old.splitlines(), new.splitlines()
    removed = added = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, old_lines, new_lines, autojunk=False
    ).get_opcodes():
        if tag in ("replace", "delete"):
            removed += sum(bool(_ASSERT_LINE.match(x)) for x in old_lines[i1:i2])
        if tag in ("replace", "insert"):
            added += sum(bool(_ASSERT_LINE.match(x)) for x in new_lines[j1:j2])
    msg = f"{_code(path)} is an existing test file; changes to tests need a human."
    if removed > added:
        msg += f" It removes {removed - added} assertion lines."
    return [msg]


def _code(text: str) -> str:
    """``text`` as a Markdown code span its own backticks cannot close."""
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    tick = "`" * (longest + 1)
    return f"{tick} {text} {tick}"


def find_violations(changes: Sequence[FileChange], limits: ChangeLimits) -> list[str]:
    """Human-readable descriptions of every limit ``changes`` exceeds."""
    violations = []
    paths = list(dict.fromkeys(c.path for c in changes))
    if len(paths) > limits.max_files:
        violations.append(
            f"{len(paths)} files changed, above the limit of {limits.max_files}."
        )
    lines = sum(c.additions + c.deletions for c in changes)
    if lines > limits.max_lines:
        violations.append(
            f"{lines} lines changed, above the limit of {limits.max_lines}."
        )
    for change in changes:
        for path in dict.fromkeys(filter(None, (change.path, change.previous_path))):
            pattern = denied_by(path, limits)
            if pattern is not None:
                note = (
                    " It is a hardline path: change_limits.allow cannot exempt it."
                    if pattern in HARDLINE
                    else ""
                )
                violations.append(
                    f"{_code(path)} matches the protected path pattern "
                    f"{_code(pattern)}.{note}"
                )
    return violations


# --- Reporting ----------------------------------------------------------------


def render_pr_section(violations: Iterable[str]) -> str:
    lines = [
        SECTION_START,
        "### Change limits exceeded",
        "",
        "This change needs a human: it is a draft, labelled "
        f"`{NEEDS_HUMAN_LABEL}`, and AutoMaintainer will not merge it under "
        "any merge policy.",
        "",
    ]
    lines += [f"- {v}" for v in violations]
    lines += [
        "",
        f"_Limits come from the server settings and the `{CONFIG_KEY}` section "
        f"of `{CONFIG_FILE}` on the base branch._",
        SECTION_END,
    ]
    return "\n".join(lines)


def upsert_pr_section(body, section: str) -> str:
    """``body`` with its change-limits section replaced by ``section``."""
    body = body if isinstance(body, str) else ""
    start, end = body.find(SECTION_START), body.find(SECTION_END)
    if start != -1 and end > start:
        return body[:start] + section + body[end + len(SECTION_END) :]
    return (body.rstrip() + "\n\n" + section) if body.strip() else section
