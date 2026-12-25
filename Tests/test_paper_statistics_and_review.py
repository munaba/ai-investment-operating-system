"""Numbers and evidence of the simulated account."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import main
from Business.position_performance_engine import PositionPerformanceEngine
from Business.reconciliation_engine import ReconciliationEngine
from Core.bootstrap import DEFAULT_PAPER_ACCOUNT_ID
from Core.composition_root import build_application


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from Core.init_command import run_init

    monkeypatch.setenv("DB_PATH", str(tmp_path / "app.db"))
    assert run_init(print_fn=lambda text: None) == 0
    with build_application() as graph:
        graph.notification_manager.notify = lambda event: None
        yield graph


def _positions(*rows: tuple[str, float]) -> list[SimpleNamespace]:
    return [SimpleNamespace(status=status, realized_pnl=pnl) for status, pnl in rows]


def test_a_position_that_was_never_sold_is_not_break_even() -> None:
    result = PositionPerformanceEngine().calculate(
        _positions(("closed", 100.0), ("closed", -40.0), ("closed", 0.0), ("open", 0.0), ("open", 25.0))
    )
    # The open position with a result was partly sold, so that part counts.
    assert (result.winning_positions, result.losing_positions, result.breakeven_positions) == (2, 1, 1)
    assert result.net_profit == 85.0


def test_an_open_outcome_is_still_pending() -> None:
    from Services.paper_review_service import PaperReviewService

    def adherence(outcome):
        entry = SimpleNamespace(decision="TAKE", risk_policy_status="ACCEPTED", outcome_status=outcome)
        return PaperReviewService._resolve_adherence(entry, approved_paper=True)

    assert [adherence(o) for o in (None, "OPEN", "CLOSED_LOSS")] == ["OUTCOME_PENDING", "OUTCOME_PENDING", "FOLLOWED"]


@pytest.mark.parametrize("difference, violations", [(3e-8, 0), (0.004, 0), (1.0, 1), (-1.0, 1)])
def test_cash_check_ignores_float_noise_but_not_a_rupiah(difference, violations) -> None:
    trade = SimpleNamespace(trade_id=1, action="BUY", quantity=300.0, fill_price=9512.5, fee=4280.625, tax=0.0)
    cash = 100_000_000.0 - 300.0 * 9512.5 - 4280.625 + difference
    found: list[str] = []
    ReconciliationEngine._check_trade_cash("paper", cash, [trade], 100_000_000.0, found, [])
    assert len(found) == violations


def test_feedback_and_decision_keep_the_account_evidence(app, capsys) -> None:
    assert main._run_observation_window_command(
        app, ["open", "--start", "2026-12-01T00:00:00+07:00", "--end", "2027-01-15T00:00:00+07:00", "--timezone",
              "Asia/Jakarta"]) == 0
    service = app.sustained_use_final_review_service
    seen: list = []
    review = service._review_service.generate_review
    service._review_service.generate_review = lambda **kw: seen.append(kw.get("account_id")) or review(**kw)
    assert main._run_sustained_use_final_command(app, ["feedback", "--rating", "4"]) == 0
    assert main._run_sustained_use_final_command(app, ["decide", "--decision", "PENDING"]) == 0
    assert seen == [DEFAULT_PAPER_ACCOUNT_ID] * 2


def test_window_times_with_and_without_an_offset_are_refused(app, capsys) -> None:
    argv = ["--start", "2026-12-01T00:00:00", "--end", "2027-01-15T00:00:00+07:00", "--timezone", "Asia/Jakarta"]
    assert main._run_observation_window_command(app, ["open", *argv]) == 1
    assert "offset" in capsys.readouterr().out
