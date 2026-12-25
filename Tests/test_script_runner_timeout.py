"""The scenario-script runner stops a hung script, including its children."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from Tests.conftest import ScriptFailure, run_bounded

_CHILD_OUTLIVES_TIMEOUT = (
    "import subprocess, sys, time\n"
    "print('last step before the hang', flush=True)\n"
    "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(25)'])\n"
    "time.sleep(25)\n"
)


def test_a_hung_grandchild_does_not_outlive_the_timeout(tmp_path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(ScriptFailure, match="(?s)timed out after 2s.*last step before the hang"):
        run_bounded([sys.executable, "-c", _CHILD_OUTLIVES_TIMEOUT], cwd=tmp_path, env=dict(os.environ), timeout=2)
    assert time.monotonic() - started < 15


def test_output_and_exit_code_are_returned(tmp_path: Path) -> None:
    code, output = run_bounded([sys.executable, "-c", "import sys; print('hi'); sys.exit(3)"],
                               cwd=tmp_path, env=dict(os.environ), timeout=30)
    assert (code, output.strip()) == (3, "hi")
