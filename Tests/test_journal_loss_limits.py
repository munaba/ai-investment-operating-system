"""The daily loss limit cannot be bypassed by how a journal entry is closed."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from Tests.test_journal_service import _build, _set_limits, _success_brief


@pytest.fixture()
def journal(tmp_path):
    manager, briefs, limits, _, service = _build(tmp_path / "journal.db")
    _set_limits(limits, max_daily_loss=2_500.0, loss_streak_cooldown=0, max_trades_per_day=20)
    yield service, briefs
    manager.close_all()


def _take(service, briefs, **brief):
    return service.record_decision(_success_brief(briefs, **brief).brief_id, "TAKE")


def test_losses_add_up_to_the_daily_limit(journal) -> None:
    service, briefs = journal
    for _ in range(2):  # each loses exactly 1R = 1,000
        service.record_outcome(_take(service, briefs).entry_id, outcome_status="CLOSED_LOSS", exit_price=8_820.0)
    third = _take(service, briefs)
    assert third.risk_policy_status == "ACCEPTED"  # 2,000 < 2,500
    service.record_outcome(third.entry_id, outcome_status="CLOSED_LOSS", exit_price=8_820.0)
    blocked = _take(service, briefs)
    assert blocked.risk_policy_status == "RISK_REJECTED" and "daily loss" in blocked.risk_policy_reason


@pytest.mark.parametrize("exit_price", [None, float("nan"), float("inf"), 0.0, -5.0])
def test_a_close_needs_a_usable_exit_price(journal, exit_price) -> None:
    service, briefs = journal
    entry = _take(service, briefs)
    with pytest.raises(ValueError, match="exit.price"):
        service.record_outcome(entry.entry_id, outcome_status="closed_loss", exit_price=exit_price)
    assert service.get_by_id(entry.entry_id).outcome_status is None


def test_a_closed_loss_cannot_be_rewritten(journal) -> None:
    service, briefs = journal
    entry = _take(service, briefs)
    service.record_outcome(entry.entry_id, outcome_status="OPEN")
    service.record_outcome(entry.entry_id, outcome_status="CLOSED_LOSS", exit_price=8_820.0)
    with pytest.raises(ValueError, match="already CLOSED_LOSS"):
        service.record_outcome(entry.entry_id, outcome_status="CLOSED_WIN", exit_price=9_360.0)


def test_a_stale_brief_cannot_be_taken_but_can_be_skipped(journal) -> None:
    service, briefs = journal
    old = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()
    entry = _take(service, briefs, generated_at=old)
    assert entry.risk_policy_status == "RISK_REJECTED" and "old" in entry.risk_policy_reason
    skipped = service.record_decision(entry.brief_id, "SKIP")
    assert skipped.risk_policy_status == "ACCEPTED"
