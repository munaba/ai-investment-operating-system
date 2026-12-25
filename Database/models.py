"""Dataclasses for the database rows. They only carry values; the repositories read and write them.

Timestamps are ISO-8601 text in UTC unless a field says otherwise. Quantities are in shares,
and prices and amounts are in the currency of the account.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class MigrationRecord:
    """One applied migration (table ``schema_migrations``)."""

    version: int
    name: str
    applied_at: str


@dataclass
class DecisionBrief:
    """One verdict on one symbol (table ``decision_briefs``). Rows are only added.

    Only a ``SUCCESS`` row has a plan; the price, risk and size fields are None otherwise.

    Attributes:
        status: SUCCESS, NO_TRADE, DATA_STALE, DATA_ERROR, INSUFFICIENT_DATA,
            ANALYSIS_FAILED, RISK_REJECTED or POLICY_BLOCKED.
        source_snapshot_id: The ``RankingSnapshot`` it is based on, or None without one.
        reason: Why there is no plan.
        risk_amount: Money lost when the stop is hit.
        position_size: Shares, not rounded to lots.
        risk_reward_ratio: Reward divided by risk (2.0 means 2 to 1).
    """

    brief_id: int
    symbol: str
    generated_at: str
    status: str
    source_snapshot_id: Optional[int] = None
    reason: Optional[str] = None
    entry_price: Optional[float] = None
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    risk_amount: Optional[float] = None
    position_size: Optional[float] = None
    risk_reward_ratio: Optional[float] = None


@dataclass
class Account:
    """One account (table ``accounts``).

    Attributes:
        account_id: Text chosen by the caller, so it survives an export or a restore.
        mode: One of ``ACCOUNT_MODES``.
        asset_class: One of ``ACCOUNT_ASSET_CLASSES``.
        equity: Never recomputed. Use ``PortfolioSnapshot.equity`` for a real value.
        buying_power: Never recomputed.
    """

    account_id: str
    account_name: str
    mode: str
    currency: str
    asset_class: str
    cash: float
    equity: float
    buying_power: float
    created_at: str
    updated_at: str


@dataclass
class Position:
    """One holding from first buy to full sale (table ``positions``).

    A new buy after a full sale makes a new row, so account and symbol are not unique.

    Attributes:
        quantity: Shares still held.
        average_price: Average buy price per share, without fees.
        realized_pnl: Profit of the sold shares after the fee and tax of the sale, but
            before the buy fees.
        status: One of ``POSITION_STATUSES``.
        stop_loss: Below ``average_price``, or None when not set.
        take_profit: Above ``average_price``, or None when not set.
        buy_fee_accumulated: Buy fees of the shares still held. A sale lowers it in
            proportion to the shares sold, so it is 0.0 after a full sale.
        direction: Always ``"LONG"``; nothing creates ``"SHORT"``.
    """

    position_id: int
    account_id: str
    symbol: str
    quantity: float
    average_price: float
    realized_pnl: float
    status: str
    created_at: str
    updated_at: str
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    buy_fee_accumulated: float = 0.0
    direction: str = "LONG"


@dataclass
class Order:
    """One order (table ``orders``). Status and fill fields change over time.

    Attributes:
        action: ``"BUY"`` or ``"SELL"``.
        filled_price: 0.0 until the order is filled.
        filled_quantity: 0.0 until the order is filled.
        status: One of ``ORDER_STATUSES``.
        reason: Reason of the last status change, or an empty string.
        filled_at: Execution time of the trade, None until the order is filled.
        analysis_snapshot_id: The ``RankingSnapshot`` behind the order, None without one.
    """

    order_id: int
    account_id: str
    symbol: str
    action: str
    quantity: float
    requested_price: float
    filled_price: float
    filled_quantity: float
    status: str
    reason: str
    created_at: str
    updated_at: str
    filled_at: Optional[str] = None
    analysis_snapshot_id: Optional[int] = None


@dataclass
class Trade:
    """One executed order (table ``trades``). Rows are never changed or deleted.

    Attributes:
        action: ``"BUY"`` or ``"SELL"``.
        fill_price: Price per share.
        fee: Broker fee of the whole trade.
        tax: Tax of the whole trade.
    """

    trade_id: int
    order_id: int
    account_id: str
    symbol: str
    action: str
    quantity: float
    fill_price: float
    fee: float
    tax: float
    executed_at: str


@dataclass
class OrderIdempotencyKey:
    """A request key that already led to a trade (table ``order_idempotency_keys``).

    ``PaperTradingEngine`` refuses a second order with the same key.
    """

    idempotency_key: str
    account_id: str
    order_id: int
    trade_id: int
    created_at: str


@dataclass
class OrderApproval:
    """The user approval behind an order (table ``order_approvals``).

    It is written after the trade is stored, and a failure here does not undo the trade.
    So a trade without an approval row is possible. ``recorded_at`` is the time of this
    row, not the time of the approval.
    """

    order_id: int
    trade_id: int
    account_id: str
    approved: bool
    recorded_at: str


@dataclass
class BriefApproval:
    """Link from a brief to the paper order it led to (table ``brief_approvals``).

    A brief has at most one link. ``approved_at`` is the time of the user's decision and
    ``recorded_at`` the time of this row. No code writes new rows any more.
    """

    brief_id: int
    order_id: int
    trade_id: int
    approved_at: str
    recorded_at: str


@dataclass
class RankingSnapshot:
    """The result of one scan for one symbol (table ``ranking_snapshots``).

    Rows are never changed, and ``scan_time`` with ``symbol`` is unique. An error row has
    no recommendation, confidence, priority or rank.

    Attributes:
        scan_time: When the scan ran.
        confidence: HIGH, MEDIUM or LOW.
        rank: Place in the scan by ``score``; 1 is the best.
        status: ``"success"`` or ``"error"``.
        score_breakdown_json: The parts of ``score``, as JSON.
        evidence_summary: The analysis text behind the recommendation.
        error_message: Only for an error row.
    """

    snapshot_id: int
    scan_time: str
    symbol: str
    recommendation: Optional[str] = None
    confidence: Optional[str] = None
    priority: Optional[int] = None
    rank: Optional[int] = None
    status: str = "success"
    score: Optional[int] = None
    score_breakdown_json: Optional[str] = None
    evidence_summary: Optional[str] = None
    error_message: Optional[str] = None


@dataclass
class PortfolioSnapshot:
    """The state of an account at one moment (table ``portfolio_snapshots``).

    Rows are never changed. ``PortfolioSnapshotService`` computes the values.

    Attributes:
        market_value: Open positions at the market price.
        equity: ``cash + market_value``.
        realized_pnl: Sum over all positions, open and closed.
        unrealized_pnl: Sum over the open positions.
        drawdown: Largest fall of equity from an earlier peak, over all snapshots up to
            this one, as a fraction (0.1 is 10%).
        exposure: Always None; nothing computes it.
        valuation_status: FRESH, STALE or None. New rows always have None.
    """

    snapshot_id: int
    account_id: str
    cash: float
    market_value: float
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    drawdown: float
    timestamp: str
    exposure: Optional[float] = None
    valuation_status: Optional[str] = None
    """Phase G Task 3 addition (see ``Database.migrations_portfolio_
    snapshot_valuation_status``). Portfolio-level summary of the
    per-position valuation freshness labels
    ``Business.unrealized_pnl_engine.UnrealizedPnLEngine`` attached
    when composing this snapshot: ``"FRESH"`` if every open position's
    market price was fresh, ``"STALE"`` if at least one open position
    fell back to a retained last-good price, or ``None`` if freshness
    tracking was not enabled for this snapshot (the pre-Phase-G-Task-3
    default) or the account has no open positions. Never
    ``"UNAVAILABLE"`` on a persisted row -- an unavailable valuation
    fails the whole snapshot (``ValidationError``) rather than being
    persisted, per ``PortfolioSnapshotService.take_snapshot``."""


@dataclass
class RiskLimits:
    """The user's own trading limits (table ``risk_limits``). There is one row, ``"default"``.

    Attributes:
        reference_capital: Fixed amount behind the percentage, so the limit does not move
            with the account balance.
        max_risk_per_trade_percent: Percent of ``reference_capital`` (1.0 is 1%).
        max_daily_loss: Amount of money, not a percentage.
        max_trades_per_day: Accepted TAKE decisions per day.
        loss_streak_cooldown: Refuse a TAKE after this many losses in a row. 0 turns it off.
        allowed_symbols: Upper-case symbols, or None for no restriction.
    """

    id: str
    reference_capital: float
    max_risk_per_trade_percent: float
    max_daily_loss: float
    max_trades_per_day: int
    loss_streak_cooldown: int
    allowed_symbols: Optional[List[str]] = None
    updated_at: str = ""


@dataclass
class JournalEntry:
    """The user's decision on a brief (table ``journal_entries``). It never creates an order.

    The decision does not change later. The outcome fields are None until the user records
    an outcome, which is only possible for an accepted TAKE.

    Attributes:
        decision: TAKE, SKIP or WAIT.
        risk_policy_status: ACCEPTED or RISK_REJECTED. Only a TAKE can be rejected.
        planned_r: Reward/risk ratio of the brief, only for a TAKE on a SUCCESS brief.
        outcome_status: OPEN, CLOSED_WIN, CLOSED_LOSS or CLOSED_BREAKEVEN.
        realized_r: Result as a multiple of the planned risk (-1.0 is a loss at the stop).
            None when it cannot be computed.
    """

    entry_id: int
    brief_id: int
    symbol: str
    decision: str
    decided_at: str
    risk_policy_status: str
    created_at: str
    note: Optional[str] = None
    risk_policy_reason: Optional[str] = None
    planned_r: Optional[float] = None
    outcome_status: Optional[str] = None
    exit_price: Optional[float] = None
    realized_r: Optional[float] = None
    closed_at: Optional[str] = None


@dataclass
class SchedulerJobRun:
    """The latest attempt of one job on one date (table ``scheduler_job_runs``).

    No code writes new rows any more.

    Attributes:
        trading_date: IDX-local date (Asia/Jakarta), ``YYYY-MM-DD``.
        status: RUNNING, SUCCESS or FAILED.
        attempt: Starts at 1.
        finished_at: None while running.
        next_retry_at: Do not retry before this time. None when no retry is planned.
    """

    job_type: str
    trading_date: str
    status: str
    attempt: int
    started_at: str
    finished_at: Optional[str] = None
    next_retry_at: Optional[str] = None
    detail: Optional[str] = None


@dataclass
class NotificationDedupState:
    """What was last sent for one kind of alert (table ``notification_dedup_state``).

    Attributes:
        last_signature: Short form of the last alert that was sent; an equal one is not
            sent again. None when nothing was sent, or when the latest send failed.
        last_status: SENT, SUPPRESSED or FAILED, for the latest attempt.
    """

    alert_type: str
    last_signature: Optional[str]
    last_sent_at: Optional[str]
    last_status: str
    updated_at: str


@dataclass
class AuditEvent:
    """One event in the audit log (table ``audit_events``). Rows are only added.

    Attributes:
        id: None before the row is stored.
        event_type: For example ``"notification_sent"``.
        payload: Details as JSON text.
    """

    id: Optional[int]
    event_type: str
    payload: Optional[str]
    created_at: str


@dataclass
class TelegramCommandAudit:
    """One received Telegram command (table ``telegram_command_audit``). Rows are only added.

    Attributes:
        id: None before the row is stored.
        update_id: Telegram's number of the message, or None.
        status: What happened to the command, for example ``"REJECTED_UNAUTHORIZED"``.
    """

    id: Optional[int]
    update_id: Optional[int]
    chat_id: Optional[str]
    command: str
    raw_text: Optional[str]
    status: str
    detail: Optional[str]
    received_at: str


@dataclass
class TelegramInboundState:
    """How far the Telegram messages were read (table ``telegram_inbound_state``).

    After a restart, reading continues after ``last_update_id``, so no message is handled
    twice. It is None when nothing was read yet.
    """

    state_key: str
    last_update_id: Optional[int]
    updated_at: str


@dataclass
class ObservationWindow:
    """A period the operator chose to review (table ``operator_observation_windows``).

    Attributes:
        start_at: Local time in ``timezone``, stored as typed.
        end_at: Same as ``start_at``.
        timezone: For example ``"Asia/Jakarta"``.
        status: ``"ACTIVE"`` or ``"CLOSED"``. At most one window is active.
        closed_at: None while the window is active.
    """

    window_id: int
    start_at: str
    end_at: str
    timezone: str
    note: Optional[str]
    status: str
    created_at: str
    closed_at: Optional[str] = None


@dataclass
class OperatorFeedback:
    """Feedback of the operator on one window (table ``operator_feedback``).

    One window can have several rows. All answers are stored as typed.

    Attributes:
        operator_rating: Any whole number; the scale is not checked.
        concerns: JSON list of labels, ``"[]"`` when there are none.
        operator_label: Name or label of the operator.
    """

    feedback_id: int
    observation_window_id: int
    recorded_at: str
    operator_rating: Optional[int]
    alert_usefulness: Optional[str]
    data_reliability_feedback: Optional[str]
    decision_quality_feedback: Optional[str]
    workflow_usability_feedback: Optional[str]
    free_text: Optional[str]
    concerns: str = "[]"
    operator_label: Optional[str] = None


#: Values of ``FinalReviewRecord.human_decision``. Only a user's own choice replaces PENDING.
FINAL_REVIEW_DECISION_PENDING: str = "PENDING"
FINAL_REVIEW_DECISION_CONTINUE: str = "CONTINUE"
FINAL_REVIEW_DECISION_SIMPLIFY: str = "SIMPLIFY"
FINAL_REVIEW_DECISION_AUTHORIZE_FUTURE_INVESTIGATION: str = "AUTHORIZE_FUTURE_INVESTIGATION"


@dataclass
class FinalReviewRecord:
    """The review of one window and the user's decision (table ``final_review_records``).

    Each window has one row, which is updated when the evidence is refreshed.

    Attributes:
        reviewed_at: When the evidence was last refreshed.
        evidence_status: ``"COMPLETE_EVIDENCE"`` or ``"PARTIAL_EVIDENCE"``.
        known_limitations: JSON list of texts.
        operator_feedback_ids: JSON list of ``OperatorFeedback`` ids.
        human_decision: One of the ``FINAL_REVIEW_DECISION_*`` values.
        decision_note: None while PENDING, like ``decided_at`` and ``decided_by``.
    """

    review_id: int
    observation_window_id: int
    reviewed_at: str
    evidence_status: str
    known_limitations: str
    operator_feedback_ids: str
    human_decision: str
    decision_note: Optional[str]
    decided_at: Optional[str]
    decided_by: Optional[str]
    created_at: str
    updated_at: str