"""Builds the objects behind the command line: one shared database, the
repositories on it, and the services that use them.

``build_application()`` is the only place that wires them together. It opens no
network connection and runs no migration (that is ``python main.py init``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Dict

from Business.account_balance_service import AccountBalanceService
from Business.daily_report_orchestrator import DailyReportOrchestrator
from Business.decision_brief_policy import DecisionBriefPolicy
from Business.execution_policy_config import load_execution_policy
from Business.execution_rate_engine import ExecutionRateEngine
from Business.execution_service import ExecutionService
from Business.expectancy_engine import ExpectancyEngine
from Business.factor_model import IDX
from Business.failure_rate_engine import FailureRateEngine
from Business.idx_market_calendar import load_idx_market_calendar
from Business.manual_scan_service import ManualScanService
from Business.market_regime_attribution_service import MarketRegimeAttributionService
from Business.market_regime_engine import MarketRegimeEngine
from Business.market_regime_performance_engine import MarketRegimePerformanceEngine
from Business.market_regime_service import MarketRegimeService
from Business.maximum_drawdown_engine import MaximumDrawdownEngine
from Business.notification_builder import NotificationBuilder
from Business.notification_dedup_policy import load_notification_dedup_policy
from Business.notification_dispatcher import NotificationDispatcher
from Business.notification_manager import NotificationManager
from Business.order_lifecycle_service import OrderLifecycleService
from Business.paper_trading_engine import PaperTradingEngine
from Business.performance_summary_production_service import (
    PerformanceSummaryProductionService,
)
from Business.performance_summary_service import PerformanceSummaryService
from Business.portfolio_snapshot_service import PortfolioSnapshotService
from Business.position_episode_replay_engine import PositionEpisodeReplayEngine
from Business.position_manager import PositionManager
from Business.position_performance_engine import PositionPerformanceEngine
from Business.profit_factor_engine import ProfitFactorEngine
from Business.ranking_engine import RankingEngine
from Business.recommendation_service import RecommendationService
from Business.reconciliation_engine import ReconciliationEngine
from Business.report_service import ReportService
from Business.risk_ledger_policy import RiskLedgerPolicy
from Business.strategy_performance_engine import StrategyPerformanceEngine
from Business.strategy_performance_service import StrategyPerformanceService
from Business.telegram_allowlist_policy import (
    TelegramAllowlistPolicy,
    load_telegram_allowlist_policy,
)
from Business.telegram_notification_channel import TelegramNotificationChannel
from Business.trade_attribution_engine import TradeAttributionEngine
from Business.trade_attribution_service import TradeAttributionService
from Business.trade_holding_period_engine import TradeHoldingPeriodEngine
from Business.trade_statistics_engine import TradeStatisticsEngine
from Business.unrealized_pnl_engine import UnrealizedPnLEngine
from Business.win_rate_engine import WinRateEngine
from Core.config import Config, config
from Core.exceptions import ConfigurationError
from Core.logger import get_logger
from Database.account_constants import DEFAULT_RISK_MAX_ORDER_VALUE
from Database.database_config import DatabaseConfig
from Database.database_manager import DatabaseManager
from Database.sqlite_database import SQLiteDatabase
from Orchestration.decision_policy import DecisionPolicy
from Orchestration.idx_daily_scheduler import IDXDailyScheduler
from Orchestration.market_analysis_agent import MarketAnalysisAgent
from Orchestration.market_analysis_skill import MarketAnalysisSkill
from Orchestration.market_fundamental_tool import MarketFundamentalTool
from Orchestration.market_news_tool import MarketNewsTool
from Orchestration.market_price_tool import MarketPriceTool
from Orchestration.permission_context import PermissionContext
from Orchestration.permissioned_tool import PermissionedTool
from Orchestration.portfolio_analysis_skill import PortfolioAnalysisSkill
from Orchestration.telegram_command_executor import TelegramCommandExecutor
from Orchestration.telegram_inbound_control_plane import TelegramInboundControlPlane
from Orchestration.tool_registry import ToolRegistry
from Orchestration.tool_resolver import ToolResolver
from Orchestration.watchlist_analysis_skill import WatchlistAnalysisSkill
from Orchestration.watchlist_scanner import WatchlistScanner
from Repository.external.stock_data_repository import StockDataRepository
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.audit_event_repository import AuditEventRepository
from Repository.persistence.brief_approval_repository import BriefApprovalRepository
from Repository.persistence.decision_brief_repository import DecisionBriefRepository
from Repository.persistence.final_review_record_repository import (
    FinalReviewRecordRepository,
)
from Repository.persistence.journal_repository import JournalRepository
from Repository.persistence.notification_dedup_repository import (
    NotificationDedupRepository,
)
from Repository.persistence.observation_window_repository import (
    ObservationWindowRepository,
)
from Repository.persistence.operator_feedback_repository import (
    OperatorFeedbackRepository,
)
from Repository.persistence.order_approval_repository import OrderApprovalRepository
from Repository.persistence.order_idempotency_repository import (
    OrderIdempotencyRepository,
)
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.performance_repository import PerformanceRepository
from Repository.persistence.portfolio_snapshot_repository import (
    PortfolioSnapshotRepository,
)
from Repository.persistence.position_repository import PositionRepository
from Repository.persistence.risk_limits_repository import RiskLimitsRepository
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository
from Repository.persistence.snapshot_repository import SnapshotRepository
from Repository.persistence.telegram_command_audit_repository import (
    TelegramCommandAuditRepository,
)
from Repository.persistence.telegram_inbound_state_repository import (
    TelegramInboundStateRepository,
)
from Repository.persistence.trade_repository import TradeRepository
from Repository.persistence.watchlist_repository import WatchlistRepository
from Services.decision_brief_service import DecisionBriefService
from Services.health_audit_service import HealthAuditService
from Services.journal_service import JournalService
from Services.metadata_keys import MetadataKeys
from Services.notification_service import NotificationService
from Services.observation_window_service import ObservationWindowService
from Services.paper_review_service import PaperReviewService
from Services.risk_management_service import RiskManagementService
from Services.service_context import ServiceContext
from Services.sustained_use_final_review_service import SustainedUseFinalReviewService
from Services.sustained_use_report_service import SustainedUseReportService
from Services.sustained_use_review_service import SustainedUseReviewService

logger = get_logger(__name__)


@dataclass(frozen=True)
class ApplicationGraph:
    """Everything one command can use. Use it as a context manager: leaving it
    closes the database."""

    config: Config
    database_manager: DatabaseManager
    account_repository: AccountRepository
    position_repository: PositionRepository
    order_repository: OrderRepository
    trade_repository: TradeRepository
    snapshot_repository: SnapshotRepository
    decision_brief_service: DecisionBriefService
    risk_limits_repository: RiskLimitsRepository
    journal_service: JournalService
    idx_daily_scheduler: IDXDailyScheduler
    health_audit_service: HealthAuditService
    performance_repository: PerformanceRepository
    order_lifecycle_service: OrderLifecycleService
    execution_service: ExecutionService
    account_balance_service: AccountBalanceService
    position_manager: PositionManager
    order_idempotency_repository: OrderIdempotencyRepository
    order_approval_repository: OrderApprovalRepository
    paper_trading_engine: PaperTradingEngine
    manual_scan_service: ManualScanService
    notification_builder: NotificationBuilder
    telegram_notification_channel: TelegramNotificationChannel
    notification_dispatcher: NotificationDispatcher
    notification_manager: NotificationManager
    watchlist_repository: WatchlistRepository
    market_analysis_agent: MarketAnalysisAgent
    market_price_tool: MarketPriceTool
    unrealized_pnl_engine: UnrealizedPnLEngine
    portfolio_snapshot_repository: PortfolioSnapshotRepository
    portfolio_snapshot_service: PortfolioSnapshotService
    reconciliation_engine: ReconciliationEngine
    execution_rate_engine: ExecutionRateEngine
    failure_rate_engine: FailureRateEngine
    performance_summary_service: PerformanceSummaryService
    performance_summary_production_service: PerformanceSummaryProductionService
    trade_holding_period_engine: TradeHoldingPeriodEngine
    trade_attribution_engine: TradeAttributionEngine
    trade_attribution_service: TradeAttributionService
    position_episode_replay_engine: PositionEpisodeReplayEngine
    strategy_performance_engine: StrategyPerformanceEngine
    strategy_performance_service: StrategyPerformanceService
    market_regime_engine: MarketRegimeEngine
    market_regime_service: MarketRegimeService
    market_regime_performance_engine: MarketRegimePerformanceEngine
    market_regime_attribution_service: MarketRegimeAttributionService
    daily_report_orchestrator: DailyReportOrchestrator
    telegram_command_audit_repository: TelegramCommandAuditRepository
    telegram_inbound_state_repository: TelegramInboundStateRepository
    telegram_allowlist_policy: TelegramAllowlistPolicy
    telegram_command_executor: TelegramCommandExecutor
    telegram_inbound_control_plane: TelegramInboundControlPlane
    paper_review_service: PaperReviewService
    observation_window_service: ObservationWindowService
    sustained_use_review_service: SustainedUseReviewService
    sustained_use_report_service: SustainedUseReportService
    sustained_use_final_review_service: SustainedUseFinalReviewService

    def shutdown(self) -> None:
        """Close every database connection. Never raises: it runs on exit."""
        try:
            self.database_manager.close_all()
        except Exception as exc:  # noqa: BLE001
            logger.warning("ApplicationGraph.shutdown failed: %s", exc)

    def __enter__(self) -> "ApplicationGraph":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.shutdown()


# ---------------------------------------------------------------- limits ----


def _max_order_value() -> float:
    return config.get_float("RISK_MAX_ORDER_VALUE", DEFAULT_RISK_MAX_ORDER_VALUE)


def _optional_limit(name: str) -> float | None:
    """A limit that is off until the operator sets it: a guessed default would
    be worse than none."""
    raw = config.get_str(name, None)
    return config.get_float(name, 0.0) if raw and raw.strip() else None


def _halted_markets() -> frozenset[str]:
    """``MARKET_KILL_SWITCH_MARKETS``. An unknown name raises: a misspelled
    market would keep trading while the operator believes it is halted."""
    raw = config.get_str("MARKET_KILL_SWITCH_MARKETS", "") or ""
    markets = frozenset(market.strip().lower() for market in raw.split(",") if market.strip())
    unknown = markets - {"idx"}
    if unknown:
        raise ConfigurationError(f"MARKET_KILL_SWITCH_MARKETS: unknown market {', '.join(sorted(unknown))} (use idx)")
    return markets


def _halted_symbols() -> frozenset[str]:
    """``SYMBOL_KILL_SWITCH_SYMBOLS``. A symbol AIOS does not know is still
    halted but logged, since it may be a typo."""
    raw = config.get_str("SYMBOL_KILL_SWITCH_SYMBOLS", "") or ""
    symbols = frozenset(symbol.strip().upper().removesuffix(".JK") for symbol in raw.split(",") if symbol.strip())
    unknown = symbols - set(IDX.universe)
    if unknown:
        logger.warning(
            "SYMBOL_KILL_SWITCH_SYMBOLS: %s is not in the AIOS stock list. Check the spelling: "
            "only orders with exactly this name are blocked.", ", ".join(sorted(unknown)),
        )
    return symbols


# -------------------------------------------------------------- builders ----


def _build_market_tool_resolver() -> ToolResolver:
    """The three market data tools of the scan, behind the permission check."""
    permissions = PermissionContext()
    registry = ToolRegistry()
    registry.register("market_price", PermissionedTool(MarketPriceTool(), permissions))
    registry.register("market_news", PermissionedTool(MarketNewsTool(), permissions))
    registry.register("market_fundamental", PermissionedTool(MarketFundamentalTool(), permissions))
    return ToolResolver(registry)


def _build_market_analysis_agent() -> MarketAnalysisAgent:
    market_analysis_skill = MarketAnalysisSkill()
    market_analysis_skill._resolve_tool = _build_market_tool_resolver().resolve
    return MarketAnalysisAgent(market_analysis_skill, PortfolioAnalysisSkill(), WatchlistAnalysisSkill())


def _notification_service_context_factory(metadata: Dict[str, object]) -> ServiceContext:
    """Add the Telegram credentials at send time. A value the caller already
    put into ``metadata`` wins."""
    resolved = dict(metadata)
    for key, variable in (
        (MetadataKeys.TELEGRAM_BOT_TOKEN, "TELEGRAM_BOT_TOKEN"),
        (MetadataKeys.TELEGRAM_CHAT_ID, "TELEGRAM_CHAT_ID"),
    ):
        value = config.get_str(variable)
        if value and key not in resolved:
            resolved[key] = value
    return ServiceContext(
        agent_name="notification_system", provider_name="", request_id=str(uuid.uuid4()), user_input="",
        metadata=resolved,
    )


def build_application() -> ApplicationGraph:
    """Build one graph. Every part shares the same database manager."""
    database_manager = DatabaseManager(SQLiteDatabase(DatabaseConfig.from_env()))
    account_repository = AccountRepository(database_manager)
    watchlist_repository = WatchlistRepository(database_manager)
    position_repository = PositionRepository(database_manager)
    order_repository = OrderRepository(database_manager)
    trade_repository = TradeRepository(database_manager)
    snapshot_repository = SnapshotRepository(database_manager)
    performance_repository = PerformanceRepository(database_manager)
    portfolio_snapshot_repository = PortfolioSnapshotRepository(database_manager)
    order_idempotency_repository = OrderIdempotencyRepository(database_manager)
    order_approval_repository = OrderApprovalRepository(database_manager)
    decision_brief_repository = DecisionBriefRepository(database_manager)
    journal_repository = JournalRepository(database_manager)
    risk_limits_repository = RiskLimitsRepository(database_manager)
    observation_window_repository = ObservationWindowRepository(database_manager)
    scheduler_state_repository = SchedulerStateRepository(database_manager)
    audit_event_repository = AuditEventRepository(database_manager)
    notification_dedup_repository = NotificationDedupRepository(database_manager)
    telegram_command_audit_repository = TelegramCommandAuditRepository(database_manager)
    telegram_inbound_state_repository = TelegramInboundStateRepository(database_manager)

    # Notifications
    notification_service = NotificationService()
    notification_builder = NotificationBuilder()
    telegram_notification_channel = TelegramNotificationChannel(
        notification_service=notification_service, service_context_factory=_notification_service_context_factory
    )
    notification_dispatcher = NotificationDispatcher(channels=[telegram_notification_channel])
    notification_manager = NotificationManager(notification_dispatcher)

    # Scan, briefs and journal
    market_analysis_agent = _build_market_analysis_agent()
    manual_scan_service = ManualScanService(
        WatchlistScanner(watchlist_repository, market_analysis_agent),
        RankingEngine(),
        RecommendationService(),
        ReportService(),
        snapshot_repository,
    )
    decision_brief_service = DecisionBriefService(
        snapshot_repository=snapshot_repository,
        decision_brief_policy=DecisionBriefPolicy(),
        risk_service=RiskManagementService(),
        brief_repository=decision_brief_repository,
    )
    journal_service = JournalService(
        brief_repository=decision_brief_repository,
        risk_limits_repository=risk_limits_repository,
        journal_repository=journal_repository,
        risk_ledger_policy=RiskLedgerPolicy(),
    )

    # Paper trading
    execution_policy = load_execution_policy()
    order_lifecycle_service = OrderLifecycleService(order_repository)
    execution_service = ExecutionService(order_repository, trade_repository, execution_policy)
    account_balance_service = AccountBalanceService(account_repository)
    position_manager = PositionManager(position_repository)
    paper_trading_engine = PaperTradingEngine(
        order_lifecycle_service=order_lifecycle_service,
        execution_service=execution_service,
        account_repository=account_repository,
        position_repository=position_repository,
        order_idempotency_repository=order_idempotency_repository,
        kill_switch_engaged=config.get_bool("KILL_SWITCH_ENABLED", False),
        max_order_value=_max_order_value(),
        execution_policy=execution_policy,
        account_balance_service=account_balance_service,
        position_manager=position_manager,
        notification_manager=notification_manager,
        notification_builder=notification_builder,
        order_approval_repository=order_approval_repository,
        halted_markets=_halted_markets(),
        halted_symbols=_halted_symbols(),
        max_daily_loss=_optional_limit("RISK_MAX_DAILY_LOSS"),
        max_position_value=_optional_limit("RISK_MAX_POSITION_VALUE"),
    )
    market_price_tool = MarketPriceTool()
    unrealized_pnl_engine = UnrealizedPnLEngine(market_price_tool)
    maximum_drawdown_engine = MaximumDrawdownEngine()
    portfolio_snapshot_service = PortfolioSnapshotService(
        account_repository=account_repository,
        position_repository=position_repository,
        unrealized_pnl_engine=unrealized_pnl_engine,
        maximum_drawdown_engine=maximum_drawdown_engine,
        portfolio_snapshot_repository=portfolio_snapshot_repository,
    )
    reconciliation_engine = ReconciliationEngine(
        order_repository=order_repository,
        trade_repository=trade_repository,
        account_repository=account_repository,
        position_repository=position_repository,
    )
    execution_rate_engine = ExecutionRateEngine(
        order_repository=order_repository,
    )
    failure_rate_engine = FailureRateEngine(
        snapshot_repository=snapshot_repository,
        order_repository=order_repository,
    )
    trade_statistics_engine = TradeStatisticsEngine()
    position_performance_engine = PositionPerformanceEngine()
    win_rate_engine = WinRateEngine()
    expectancy_engine = ExpectancyEngine()
    profit_factor_engine = ProfitFactorEngine()
    performance_summary_service = PerformanceSummaryService(
        trade_statistics_engine=trade_statistics_engine,
        position_performance_engine=position_performance_engine,
        win_rate_engine=win_rate_engine,
        expectancy_engine=expectancy_engine,
        profit_factor_engine=profit_factor_engine,
        maximum_drawdown_engine=maximum_drawdown_engine,
    )
    performance_summary_production_service = PerformanceSummaryProductionService(
        account_repository=account_repository,
        trade_repository=trade_repository,
        position_repository=position_repository,
        portfolio_snapshot_service=portfolio_snapshot_service,
        performance_summary_service=performance_summary_service,
    )

    daily_report_orchestrator = DailyReportOrchestrator(
        manual_scan_service=manual_scan_service,
        performance_summary_production_service=performance_summary_production_service,
        notification_builder=notification_builder,
        notification_manager=notification_manager,
    )

    # Scheduler
    idx_market_calendar = load_idx_market_calendar()
    idx_daily_scheduler = IDXDailyScheduler(
        idx_market_calendar=idx_market_calendar,
        notification_dedup_repository=notification_dedup_repository,
        notification_dedup_policy=load_notification_dedup_policy(),
        audit_event_repository=audit_event_repository,
        notification_manager=notification_manager,
    )
    health_audit_service = HealthAuditService(
        scheduler_state_repository=scheduler_state_repository,
        notification_dedup_repository=notification_dedup_repository,
        audit_event_repository=audit_event_repository,
        idx_market_calendar=idx_market_calendar,
    )

    # Reports on the simulated trades
    trade_holding_period_engine = TradeHoldingPeriodEngine()
    trade_attribution_engine = TradeAttributionEngine(DecisionPolicy())
    trade_attribution_service = TradeAttributionService(
        account_repository=account_repository,
        trade_repository=trade_repository,
        order_repository=order_repository,
        snapshot_repository=snapshot_repository,
        trade_attribution_engine=trade_attribution_engine,
        trade_holding_period_engine=trade_holding_period_engine,
    )

    position_episode_replay_engine = PositionEpisodeReplayEngine(
        trade_holding_period_engine
    )
    strategy_performance_engine = StrategyPerformanceEngine()
    strategy_performance_service = StrategyPerformanceService(
        account_repository=account_repository,
        trade_repository=trade_repository,
        order_repository=order_repository,
        position_repository=position_repository,
        position_episode_replay_engine=position_episode_replay_engine,
        strategy_performance_engine=strategy_performance_engine,
    )

    market_regime_engine = MarketRegimeEngine()
    market_regime_service = MarketRegimeService(
        stock_data_repository=StockDataRepository(),
        market_regime_engine=market_regime_engine,
    )
    market_regime_performance_engine = MarketRegimePerformanceEngine()
    market_regime_attribution_service = MarketRegimeAttributionService(
        account_repository=account_repository,
        trade_repository=trade_repository,
        position_repository=position_repository,
        watchlist_repository=watchlist_repository,
        position_episode_replay_engine=position_episode_replay_engine,
        market_regime_service=market_regime_service,
        market_regime_performance_engine=market_regime_performance_engine,
    )

    paper_review_service = PaperReviewService(
        account_repository=account_repository,
        journal_repository=journal_repository,
        decision_brief_repository=decision_brief_repository,
        brief_approval_repository=BriefApprovalRepository(database_manager),
        order_repository=order_repository,
        trade_repository=trade_repository,
        strategy_performance_service=strategy_performance_service,
        market_regime_attribution_service=market_regime_attribution_service,
        portfolio_snapshot_repository=portfolio_snapshot_repository,
    )

    observation_window_service = ObservationWindowService(window_repository=observation_window_repository)
    sustained_use_review_service = SustainedUseReviewService(
        observation_window_repository=observation_window_repository,
        scheduler_state_repository=scheduler_state_repository,
        audit_event_repository=audit_event_repository,
        notification_dedup_repository=notification_dedup_repository,
        telegram_command_audit_repository=telegram_command_audit_repository,
        decision_brief_repository=decision_brief_repository,
        journal_repository=journal_repository,
        paper_review_service=paper_review_service,
        reconciliation_engine=reconciliation_engine,
        portfolio_snapshot_repository=portfolio_snapshot_repository,
    )
    sustained_use_report_service = SustainedUseReportService()

    sustained_use_final_review_service = SustainedUseFinalReviewService(
        observation_window_repository=observation_window_repository,
        sustained_use_review_service=sustained_use_review_service,
        operator_feedback_repository=OperatorFeedbackRepository(database_manager),
        final_review_record_repository=FinalReviewRecordRepository(database_manager),
    )

    # Commands that arrive through Telegram
    telegram_allowlist_policy = load_telegram_allowlist_policy()
    telegram_command_executor = TelegramCommandExecutor(
        manual_scan_service, decision_brief_service, journal_service, performance_summary_production_service
    )
    telegram_inbound_control_plane = TelegramInboundControlPlane(
        telegram_allowlist_policy,
        telegram_command_executor,
        telegram_command_audit_repository,
        telegram_inbound_state_repository,
        notification_service,
        bot_token=config.get_str("TELEGRAM_BOT_TOKEN", "") or "",
    )

    return ApplicationGraph(
        config=config,
        database_manager=database_manager,
        account_repository=account_repository,
        watchlist_repository=watchlist_repository,
        market_analysis_agent=market_analysis_agent,
        position_repository=position_repository,
        order_repository=order_repository,
        trade_repository=trade_repository,
        snapshot_repository=snapshot_repository,
        decision_brief_service=decision_brief_service,
        risk_limits_repository=risk_limits_repository,
        journal_service=journal_service,
        idx_daily_scheduler=idx_daily_scheduler,
        health_audit_service=health_audit_service,
        performance_repository=performance_repository,
        order_lifecycle_service=order_lifecycle_service,
        execution_service=execution_service,
        account_balance_service=account_balance_service,
        position_manager=position_manager,
        order_idempotency_repository=order_idempotency_repository,
        order_approval_repository=order_approval_repository,
        paper_trading_engine=paper_trading_engine,
        manual_scan_service=manual_scan_service,
        notification_builder=notification_builder,
        telegram_notification_channel=telegram_notification_channel,
        notification_dispatcher=notification_dispatcher,
        notification_manager=notification_manager,
        market_price_tool=market_price_tool,
        unrealized_pnl_engine=unrealized_pnl_engine,
        portfolio_snapshot_repository=portfolio_snapshot_repository,
        portfolio_snapshot_service=portfolio_snapshot_service,
        performance_summary_service=performance_summary_service,
        performance_summary_production_service=performance_summary_production_service,
        trade_holding_period_engine=trade_holding_period_engine,
        trade_attribution_engine=trade_attribution_engine,
        trade_attribution_service=trade_attribution_service,
        position_episode_replay_engine=position_episode_replay_engine,
        strategy_performance_engine=strategy_performance_engine,
        strategy_performance_service=strategy_performance_service,
        market_regime_engine=market_regime_engine,
        market_regime_service=market_regime_service,
        market_regime_performance_engine=market_regime_performance_engine,
        market_regime_attribution_service=market_regime_attribution_service,
        daily_report_orchestrator=daily_report_orchestrator,
        reconciliation_engine=reconciliation_engine,
        execution_rate_engine=execution_rate_engine,
        failure_rate_engine=failure_rate_engine,
        telegram_command_audit_repository=telegram_command_audit_repository,
        telegram_inbound_state_repository=telegram_inbound_state_repository,
        telegram_allowlist_policy=telegram_allowlist_policy,
        telegram_command_executor=telegram_command_executor,
        telegram_inbound_control_plane=telegram_inbound_control_plane,
        paper_review_service=paper_review_service,
        observation_window_service=observation_window_service,
        sustained_use_review_service=sustained_use_review_service,
        sustained_use_report_service=sustained_use_report_service,
        sustained_use_final_review_service=sustained_use_final_review_service,
    )
