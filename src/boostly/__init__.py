"""Boostly Python SDK — Telegram advertising and monetization API.

Official client for the Boostly API (https://www.boostlyofficial.online): tasks for Telegram bot users, task
checks, mandatory subscription, events and webhooks, impressions, the bot factory and the advertiser API.

    from boostly import Boostly

    with Boostly("PLATFORM_KEY") as boostly:          # or set BOOSTLY_API_KEY
        page = boostly.tasks(user_id, language_code="en")
        for task in page.tasks:
            ...  # a button: task.title -> task.url
        result = boostly.check(user_id, task_id)
        if result.rewardable:
            give_reward_once(user_id, result.id)

``AsyncBoostly`` has the same methods for asyncio (aiogram, python-telegram-bot).
"""

from ._async import AsyncBoostly, AsyncBoostlyAdvertiser, AsyncBoostlyFactory
from ._sync import Boostly, BoostlyAdvertiser, BoostlyFactory
from ._transport import DEFAULT_BASE_URL, NO_RETRY, RetryPolicy
from ._version import __version__
from .errors import (
    AuthenticationError,
    BadRequestError,
    BoostlyAPIError,
    BoostlyConnectionError,
    BoostlyError,
    BoostlyTimeoutError,
    ConflictError,
    IdempotencyConflictError,
    InsufficientFundsError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
    UnexpectedRedirectError,
    UnexpectedResponseError,
    ValidationError,
    WebhookSignatureError,
)
from .models import (
    AdShowResult,
    ApiKey,
    Audience,
    Balance,
    BatchCheckResult,
    BotSource,
    BotStats,
    Campaign,
    CampaignCreated,
    CampaignDay,
    CampaignFunding,
    CampaignProtection,
    CampaignsMeta,
    CatalogItem,
    CheckResult,
    ConnectResult,
    Event,
    FactoryBot,
    FactoryBotPage,
    FactoryKey,
    FactoryKeyStatus,
    GateResult,
    HistoryEntry,
    PriceTier,
    SelfTest,
    SelfTestCheck,
    Status,
    Task,
    TaskList,
    Transfer,
    TransferRecipient,
    WebhookConfig,
    WebhookStatus,
    WebhookTestResult,
)
from .money import format_usd, minor_to_usd, usd_to_minor
from .webhooks import WEBHOOK_TOLERANCE, parse_webhook, rewardable, verify_webhook

__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "RetryPolicy",
    "NO_RETRY",
    # clients
    "Boostly",
    "AsyncBoostly",
    "BoostlyFactory",
    "AsyncBoostlyFactory",
    "BoostlyAdvertiser",
    "AsyncBoostlyAdvertiser",
    # helpers
    "rewardable",
    "verify_webhook",
    "parse_webhook",
    "WEBHOOK_TOLERANCE",
    "minor_to_usd",
    "usd_to_minor",
    "format_usd",
    # errors
    "BoostlyError",
    "BoostlyConnectionError",
    "BoostlyTimeoutError",
    "BoostlyAPIError",
    "BadRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "InsufficientFundsError",
    "IdempotencyConflictError",
    "ValidationError",
    "RateLimitError",
    "ServerError",
    "UnexpectedResponseError",
    "UnexpectedRedirectError",
    "WebhookSignatureError",
    # models
    "Task",
    "TaskList",
    "CheckResult",
    "BatchCheckResult",
    "GateResult",
    "AdShowResult",
    "Event",
    "WebhookConfig",
    "WebhookStatus",
    "WebhookTestResult",
    "SelfTest",
    "SelfTestCheck",
    "BotStats",
    "FactoryBot",
    "FactoryBotPage",
    "ConnectResult",
    "BotSource",
    "FactoryKey",
    "FactoryKeyStatus",
    "ApiKey",
    "Balance",
    "TransferRecipient",
    "Transfer",
    "HistoryEntry",
    "PriceTier",
    "CampaignsMeta",
    "Audience",
    "CampaignProtection",
    "CampaignDay",
    "Campaign",
    "CampaignCreated",
    "CampaignFunding",
    "CatalogItem",
    "Status",
]
