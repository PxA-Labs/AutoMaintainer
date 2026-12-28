"""Alias: ``github_guard`` is ``automaintainer._runtime.github_guard``.

The module moved into the automaintainer package so the wheel installs no
generic top-level names. This file makes the old name the same module object
(not a copy), so ``import github_guard`` and ``mock.patch("github_guard.<name>")`` reach the
code that actually runs. New code imports the package path.
"""

import sys

from automaintainer._runtime import github_guard as _module

sys.modules[__name__] = _module
