"""Contract tests for the immutable ExecutionRequest (Activation 12.11)."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from Orchestration.execution_request import (
    ExecutionRequest,
    fingerprint,
    normalize_execution_request,
)


def _raw(**over):
    raw = dict(
        account_id=" acc-1 ",
        symbol=" bbca ",
        action=" buy ",
        quantity="100",
        requested_price="9250.5",
        executed_at=" 2026-12-04T09:00:00+07:00 ",
        stop_loss=None,
        signal_evidence=SimpleNamespace(snapshot_id="snap-1"),
    )
    raw.update(over)
    return raw


def test_normalize_strips_uppercases_and_casts():
    req = normalize_execution_request(**_raw(stop_loss="9000"))
    assert req.account_id == "acc-1"
    assert req.symbol == "BBCA"
    assert req.action == "BUY"
    assert req.quantity == 100.0
    assert req.requested_price == 9250.5
    assert req.executed_at == "2026-12-04T09:00:00+07:00"
    assert req.stop_loss == 9000.0


def test_stop_loss_none_stays_none():
    assert normalize_execution_request(**_raw()).stop_loss is None


def test_missing_signal_evidence_is_rejected():
    with pytest.raises(ValueError):
        normalize_execution_request(**_raw(signal_evidence=None))


def test_request_is_frozen():
    req = normalize_execution_request(**_raw())
    assert isinstance(req, ExecutionRequest)
    with pytest.raises(dataclasses.FrozenInstanceError):
        req.quantity = 1.0


def test_fingerprint_is_stable_across_equivalent_inputs():
    a = normalize_execution_request(**_raw())
    b = normalize_execution_request(
        **_raw(symbol="BBCA", action="BUY", account_id="acc-1")
    )
    assert fingerprint(a) == fingerprint(b)
    assert len(fingerprint(a)) == 64


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", "200"),
        ("requested_price", "9300"),
        ("action", "sell"),
        ("symbol", "tlkm"),
        ("stop_loss", "9000"),
        ("signal_evidence", SimpleNamespace(snapshot_id="snap-2")),
    ],
)
def test_fingerprint_changes_when_a_bound_field_changes(field, value):
    base = fingerprint(normalize_execution_request(**_raw()))
    changed = fingerprint(normalize_execution_request(**_raw(**{field: value})))
    assert base != changed
