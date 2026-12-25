"""A paper order is all or nothing, and pays fees on its real value."""
from __future__ import annotations

import pytest

from Core.exceptions import ValidationError
from Tests.test_paper_trading_engine import _build_engine

CASH = 100_000_000.0
ORDER = dict(
    account_id="paper-id", symbol="BBCA", action="BUY", quantity=100.0, requested_price=9_500.0,
    executed_at="2026-12-23T03:00:00+00:00", signal_evidence={"note": "test"}, user_approval=True,
    idempotency_key="order-1",
)


@pytest.fixture()
def paper(tmp_path):
    engine, repos = _build_engine(str(tmp_path), cash=CASH)
    yield engine, repos
    repos["order"]._database_manager.close_all()


def _assert_nothing_filled(repos) -> None:
    assert repos["account"].get_by_id("paper-id").cash == CASH
    assert repos["position"].get_open_position("paper-id", "BBCA") is None
    assert repos["trade"].list_all() == []
    assert repos["idempotency"].get_by_key("order-1") is None
    assert [o.status for o in repos["order"].list_all()] == ["REJECTED"]


def test_order_with_an_invalid_stop_loss_changes_nothing(paper) -> None:
    engine, repos = paper
    with pytest.raises(ValidationError, match="stop_loss"):
        engine.submit_order(**ORDER, stop_loss=20_000.0)
    _assert_nothing_filled(repos)


def test_failure_between_fill_and_cash_update_changes_nothing_and_can_be_retried(paper, monkeypatch) -> None:
    engine, repos = paper
    with monkeypatch.context() as patch:
        def crash(trade):
            raise RuntimeError("power cut")

        patch.setattr(engine._account_balance_service, "apply_trade", crash)
        with pytest.raises(RuntimeError, match="power cut"):
            engine.submit_order(**ORDER)
    _assert_nothing_filled(repos)

    engine.submit_order(**ORDER, stop_loss=9_000.0)  # same key: the first attempt never happened
    assert len(repos["trade"].list_all()) == 1
    assert repos["position"].get_open_position("paper-id", "BBCA").stop_loss == 9_000.0


def test_idx_fees_are_a_share_of_the_order_value(paper) -> None:
    engine, repos = paper
    buy = engine.submit_order(**ORDER)
    assert (buy.fee, buy.tax) == (1_425.0, 0.0)  # 0.15% of 950,000
    sell = engine.submit_order(**{**ORDER, "action": "SELL", "idempotency_key": "order-2"})
    assert (sell.fee, sell.tax) == (1_425.0, 950.0)
    assert repos["account"].get_by_id("paper-id").cash == CASH - 1_425.0 - 1_425.0 - 950.0  # 0.4% round trip
