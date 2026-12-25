"""Names of the ``ServiceContext.metadata`` keys.

Use these constants, so a typo raises an error instead of missing a value silently.
Default values live in ``Core.request_defaults``.
"""

from __future__ import annotations


class MetadataKeys:
    """Key names, grouped by the service that writes or reads them."""

    # --- Request-level ---
    TICKER = "ticker"
    PERIOD = "period"
    INTERVAL = "interval"
    MAX_NEWS = "max_news"

    # --- StockService ---
    HISTORY = "history"
    INFO = "info"
    PRICE = "harga"
    PER = "per"
    ROE = "roe"
    DIVIDEND_YIELD = "dividend_yield"

    # --- NewsService ---
    NEWS = "news"
    TOTAL_NEWS = "total_news"

    # --- RiskManagementService ---
    ENTRY_PRICE = "entry_price"
    STOP_LOSS_PERCENT = "stop_loss_percent"
    TAKE_PROFIT_PERCENT = "take_profit_percent"
    RISK_PER_TRADE_PERCENT = "risk_per_trade_percent"
    ACCOUNT_BALANCE = "account_balance"
    STOP_LOSS_PRICE = "stop_loss_price"
    TAKE_PROFIT_PRICE = "take_profit_price"
    RISK_AMOUNT = "risk_amount"
    POSITION_SIZE = "position_size"
    RISK_REWARD_RATIO = "risk_reward_ratio"

    # --- NotificationService ---
    CHANNEL = "channel"
    MESSAGE = "message"
    IMAGE_PATH = "image_path"
    TITLE = "title"
    WEBHOOK_URL = "webhook_url"
    TELEGRAM_BOT_TOKEN = "telegram_bot_token"
    TELEGRAM_CHAT_ID = "telegram_chat_id"
