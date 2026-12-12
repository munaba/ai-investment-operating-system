"""conftest must turn a counted-only check() failure into a failing test."""

from types import SimpleNamespace

import pytest

from Tests.conftest import soft_check_guard


@pytest.mark.parametrize("counter", ["FAIL", "_FAIL"])
def test_new_soft_failure_fails_the_test(counter):
    module = SimpleNamespace(**{counter: 0})
    guard = soft_check_guard(module)
    next(guard)
    setattr(module, counter, 1)
    with pytest.raises(AssertionError):
        next(guard)


def test_earlier_failures_and_modules_without_counters_pass():
    for module in (SimpleNamespace(FAIL=2), SimpleNamespace()):
        guard = soft_check_guard(module)
        next(guard)
        with pytest.raises(StopIteration):
            next(guard)
