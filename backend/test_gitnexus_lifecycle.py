"""GitNexus child process is reaped on shutdown (#61)."""

import subprocess
import sys

import pytest

from main import _stop_gitnexus

IGNORE_SIGTERM = (
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN);"
    "print('ready', flush=True); time.sleep(60)"
)


def test_stops_and_reaps_a_running_process():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    _stop_gitnexus(proc, timeout=5)
    assert proc.returncode is not None


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM is not catchable")
def test_kills_a_process_that_ignores_sigterm():
    proc = subprocess.Popen(
        [sys.executable, "-c", IGNORE_SIGTERM], stdout=subprocess.PIPE
    )
    with proc.stdout:
        proc.stdout.readline()  # the SIGTERM handler is installed
        _stop_gitnexus(proc, timeout=0.5)
    assert proc.returncode is not None


def test_already_exited_process_is_left_alone():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    _stop_gitnexus(proc)
    assert proc.returncode == 0
