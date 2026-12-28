"""Alias: ``pause`` is ``automaintainer._runtime.pause``.

The module moved into the automaintainer package so the wheel installs no
generic top-level names. This file makes the old name the same module object
(not a copy), so ``import pause`` and ``mock.patch("pause.<name>")`` reach the
code that actually runs. New code imports the package path.
"""

import sys

from automaintainer._runtime import pause as _module

sys.modules[__name__] = _module
