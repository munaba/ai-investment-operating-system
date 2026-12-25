"""Test data for the paper review: a brief that became a simulated order."""
from types import SimpleNamespace


class BriefOrders:
    """Submits the plan of a brief and stores the link between the two."""

    def __init__(self, decision_brief_repository, brief_approval_repository, paper_trading_engine) -> None:
        self._briefs, self._links = decision_brief_repository, brief_approval_repository
        self._engine = paper_trading_engine

    def approve_and_submit(self, brief_id, approved, account_id, executed_at) -> SimpleNamespace:
        brief = self._briefs.get_by_id(brief_id)
        trade = self._engine.submit_order(
            account_id=account_id, symbol=brief.symbol, action="BUY", quantity=brief.position_size,
            requested_price=brief.entry_price, executed_at=executed_at, signal_evidence={"decision_brief_id": brief_id},
            user_approval=approved, idempotency_key=f"decision-brief-{brief_id}",
        )
        link = self._links.create(
            brief_id=brief_id, order_id=trade.order_id, trade_id=trade.trade_id, approved_at=executed_at
        )
        return SimpleNamespace(trade=trade, link=link, link_error=None)
