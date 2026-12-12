"""Typed answers of the Boostly API.

Every model is an immutable dataclass with the fields this SDK version knows. The full JSON answer is kept in
``raw`` (fields Boostly adds later appear there first). For code written against the earlier dict-based client,
``model["field"]`` and ``model.get("field")`` read ``raw`` as before.

Money is always an integer number of minor units: **1 unit = 1/10000 USD** (``price_unit`` in answers). Use
:func:`boostly.money.minor_to_usd` to show it; never use ``float`` for money.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Mapping, Optional

from . import _parse as p

__all__ = [
    "BoostlyObject",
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
    "SelfTestCheck",
    "SelfTest",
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


@dataclass(frozen=True, kw_only=True)
class BoostlyObject:
    """Base of all models: typed fields plus the original answer in ``raw``."""

    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def __contains__(self, key: object) -> bool:
        return key in self.raw

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)

    def to_dict(self) -> Dict[str, Any]:
        """The original JSON answer as a new dict."""
        return dict(self.raw)


# ── Platform API (/v1, the bot's platform key) ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True, kw_only=True)
class Task(BoostlyObject):
    """One task to show as a button: text ``title``, link ``url`` exactly as given (do not change or shorten it)."""

    id: str
    url: str
    title: str = ""
    kind: Optional[str] = None
    source: Optional[str] = None
    paid: bool = True
    publisher_minor: Optional[int] = None
    currency: Optional[str] = None
    expires_at: Optional[int] = None
    photo: Optional[str] = None
    status: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "task") -> Task:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            url=p.req(d, "url", str, where),
            title=p.opt(d, "title", str, where, ""),
            kind=p.opt(d, "kind", str, where),
            source=p.opt(d, "source", str, where),
            paid=p.opt(d, "paid", bool, where, True),
            publisher_minor=p.opt(d, "publisher_minor", int, where),
            currency=p.opt(d, "currency", str, where),
            expires_at=p.opt(d, "expires_at", int, where),
            photo=p.opt(d, "photo", str, where),
            status=p.opt(d, "status", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class TaskList(BoostlyObject):
    """Answer of ``GET /v1/tasks``. With ``onboarding_required`` the first task is the user's first entry."""

    tasks: List[Task]
    empty_reason: Optional[str] = None
    onboarding_required: bool = False

    def __iter__(self) -> Iterator[Task]:
        return iter(self.tasks)

    def __len__(self) -> int:
        return len(self.tasks)

    @classmethod
    def parse(cls, data: Any, where: str = "tasks") -> TaskList:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            tasks=p.items(d, "tasks", Task.parse, where, required=True),
            empty_reason=p.opt(d, "empty_reason", str, where),
            onboarding_required=p.opt(d, "onboarding_required", bool, where, False),
        )


@dataclass(frozen=True, kw_only=True)
class CheckResult(BoostlyObject):
    """Result of a task check. Give a reward only when :attr:`rewardable` is true, once per task ``id``.

    ``status``: ``confirmed``, ``incomplete`` (``code`` ``open_required``: the user did not open the task by its
    button), ``pending``, ``verification_error`` (``retryable``: check again later), ``rejected``, ``unavailable``,
    ``reverted``, ``not_counted``; in a batch also ``not_found``.
    """

    id: str
    status: str
    credited: Optional[bool] = None
    paid: Optional[bool] = None
    op: bool = False
    payout: Optional[str] = None
    publisher_minor: Optional[int] = None
    release_at: Optional[int] = None
    source: Optional[str] = None
    code: Optional[str] = None
    refresh_tasks: bool = False
    retryable: bool = False

    @property
    def rewardable(self) -> bool:
        """Confirmed, paid, and not a mandatory-subscription (ОП) task."""
        return self.status == "confirmed" and self.paid is not False and not self.op

    @classmethod
    def parse(cls, data: Any, where: str = "check") -> CheckResult:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            status=p.req(d, "status", str, where),
            credited=p.opt(d, "credited", bool, where),
            paid=p.opt(d, "paid", bool, where),
            op=p.opt(d, "op", bool, where, False),
            payout=p.opt(d, "payout", str, where),
            publisher_minor=p.opt(d, "publisher_minor", int, where),
            release_at=p.opt(d, "release_at", int, where),
            source=p.opt(d, "source", str, where),
            code=p.opt(d, "code", str, where),
            refresh_tasks=p.opt(d, "refresh_tasks", bool, where, False),
            retryable=p.opt(d, "retryable", bool, where, False),
        )


@dataclass(frozen=True, kw_only=True)
class BatchCheckResult(BoostlyObject):
    """Answer of ``POST /v1/tasks/check``. ``confirmed_ids`` are the tasks you may reward."""

    results: List[CheckResult]
    confirmed_ids: List[str]
    unavailable_ids: List[str] = field(default_factory=list)
    refresh_tasks: bool = False

    @classmethod
    def parse(cls, data: Any, where: str = "check_many") -> BatchCheckResult:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            results=p.items(d, "results", CheckResult.parse, where, required=True),
            confirmed_ids=p.str_list(d, "confirmed_ids", where),
            unavailable_ids=p.str_list(d, "unavailable_ids", where),
            refresh_tasks=p.opt(d, "refresh_tasks", bool, where, False),
        )

    @classmethod
    def merge(cls, parts: List[BatchCheckResult]) -> BatchCheckResult:
        results = [r for part in parts for r in part.results]
        confirmed = list(dict.fromkeys(i for part in parts for i in part.confirmed_ids))
        gone = list(dict.fromkeys(i for part in parts for i in part.unavailable_ids))
        refresh = any(part.refresh_tasks for part in parts)
        raw = {
            "results": [dict(r.raw) for r in results],
            "confirmed_ids": confirmed,
            "unavailable_ids": gone,
            "refresh_tasks": refresh,
        }
        return cls(raw=raw, results=results, confirmed_ids=confirmed, unavailable_ids=gone, refresh_tasks=refresh)


@dataclass(frozen=True, kw_only=True)
class GateResult(BoostlyObject):
    """Mandatory subscription (ОП). ``access`` true: let the user in. Otherwise show ``text`` and ``tasks``.

    ``fail_open`` is true when Boostly could not be asked and the SDK let the user in, as the API asks.
    """

    access: bool
    tasks: List[Task] = field(default_factory=list)
    text: Optional[str] = None
    sent_by: Optional[str] = None
    code: Optional[str] = None
    results: Dict[str, str] = field(default_factory=dict)
    fail_open: bool = False

    @classmethod
    def parse(cls, data: Any, where: str = "gate") -> GateResult:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            access=p.req(d, "access", bool, where),
            tasks=p.items(d, "tasks", Task.parse, where),
            text=p.opt(d, "text", str, where),
            sent_by=p.opt(d, "sent_by", str, where),
            code=p.opt(d, "code", str, where),
            results=p.str_map(d, "results", where),
            fail_open=p.opt(d, "fail_open", bool, where, False),
        )

    @classmethod
    def opened(cls) -> GateResult:
        return cls(raw={"access": True, "fail_open": True, "tasks": []}, access=True, fail_open=True)


@dataclass(frozen=True, kw_only=True)
class AdShowResult(BoostlyObject):
    """``shown`` false: ``reason`` is ``no_ad``, ``bot_token_needed``, ``telegram_refused`` or
    ``delivery_unconfirmed``."""

    shown: bool
    reason: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "ads_show") -> AdShowResult:
        d = p.mapping(data, where)
        return cls(raw=d, shown=p.req(d, "shown", bool, where), reason=p.opt(d, "reason", str, where))


@dataclass(frozen=True, kw_only=True)
class Event(BoostlyObject):
    """One event of ``GET /v1/events`` or of a webhook. Deduplicate by ``id``: delivery is at-least-once."""

    sequence: int
    id: str
    payload: Dict[str, Any]
    created_at: Optional[str] = None

    @property
    def type(self) -> Optional[str]:
        """``task.confirmed``, ``task.paid``, ``task.reverted``, ``task.not_counted`` or ``webhook.test``."""
        value = self.payload.get("event")
        return value if isinstance(value, str) else None

    @property
    def task_id(self) -> Optional[str]:
        value = self.payload.get("task_id")
        return value if isinstance(value, str) else None

    @classmethod
    def parse(cls, data: Any, where: str = "event") -> Event:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            sequence=p.req(d, "sequence", int, where),
            id=p.req(d, "id", str, where),
            payload=p.req(d, "payload", dict, where),
            created_at=p.opt(d, "created_at", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class WebhookConfig(BoostlyObject):
    """Answer of setting or deleting the webhook. Store ``webhook_secret``: it is shown once, a new one each time."""

    webhook_url: Optional[str]
    webhook_secret: Optional[str] = field(default=None, repr=False)

    @classmethod
    def parse(cls, data: Any, where: str = "webhook") -> WebhookConfig:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            webhook_url=p.opt(d, "webhook_url", str, where),
            webhook_secret=p.opt(d, "webhook_secret", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class WebhookStatus(BoostlyObject):
    webhook_url: Optional[str]
    failures: int = 0
    waiting: int = 0
    last_error: Optional[str] = None
    retry_at: Optional[int] = None

    @classmethod
    def parse(cls, data: Any, where: str = "webhook_status") -> WebhookStatus:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            webhook_url=p.opt(d, "webhook_url", str, where),
            failures=p.opt(d, "failures", int, where, 0),
            waiting=p.opt(d, "waiting", int, where, 0),
            last_error=p.opt(d, "last_error", str, where),
            retry_at=p.opt(d, "retry_at", int, where),
        )


@dataclass(frozen=True, kw_only=True)
class WebhookTestResult(BoostlyObject):
    delivered: bool

    @classmethod
    def parse(cls, data: Any, where: str = "webhook_test") -> WebhookTestResult:
        d = p.mapping(data, where)
        return cls(raw=d, delivered=p.req(d, "delivered", bool, where))


@dataclass(frozen=True, kw_only=True)
class SelfTestCheck(BoostlyObject):
    id: str
    state: str
    title: Optional[str] = None
    detail: Optional[str] = None
    fix: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "check") -> SelfTestCheck:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            state=p.req(d, "state", str, where),
            title=p.opt(d, "title", str, where),
            detail=p.opt(d, "detail", str, where),
            fix=p.opt(d, "fix", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class SelfTest(BoostlyObject):
    """How ready the integration is (``readiness`` in percent) and what to fix (``checks`` whose ``state`` is not
    ``ok``)."""

    readiness: int
    checks: List[SelfTestCheck]
    checked_at: Optional[int] = None

    @classmethod
    def parse(cls, data: Any, where: str = "self_test") -> SelfTest:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            readiness=p.req(d, "readiness", int, where),
            checks=p.items(d, "checks", SelfTestCheck.parse, where),
            checked_at=p.opt(d, "checked_at", int, where),
        )


@dataclass(frozen=True, kw_only=True)
class BotStats(BoostlyObject):
    """Earnings of one bot in minor units (1/10000 USD)."""

    id: str
    earned_minor: int
    held_minor: int
    bot_id: Optional[int] = None
    own_confirmed: int = 0
    network_confirmed: int = 0
    currency: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "stats") -> BotStats:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            earned_minor=p.req(d, "earned_minor", int, where),
            held_minor=p.req(d, "held_minor", int, where),
            bot_id=p.opt(d, "bot_id", int, where),
            own_confirmed=p.opt(d, "own_confirmed", int, where, 0),
            network_confirmed=p.opt(d, "network_confirmed", int, where, 0),
            currency=p.opt(d, "currency", str, where),
        )


# ── Bot factory (/v1/factory, the factory key) ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True, kw_only=True)
class FactoryBot(BoostlyObject):
    """A bot connected through the factory. ``api_key`` is present only right after it was created."""

    id: str
    bot_id: int
    status: str
    is_active: bool = False
    username: Optional[str] = None
    max_tasks: Optional[int] = None
    refresh_seconds: Optional[int] = None
    only_channels: Optional[bool] = None
    op_enabled: Optional[bool] = None
    op_tasks: Optional[int] = None
    min_price: Optional[int] = None
    direct_task_links: Optional[bool] = None
    smart_order: Optional[bool] = None
    ownership_verified: Optional[bool] = None
    moderation_reason: Optional[str] = None
    excluded_topics: List[str] = field(default_factory=list)
    excluded_offers: List[str] = field(default_factory=list)
    api_key: Optional[str] = field(default=None, repr=False)

    @classmethod
    def parse(cls, data: Any, where: str = "bot") -> FactoryBot:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            bot_id=p.req(d, "bot_id", int, where),
            status=p.req(d, "status", str, where),
            is_active=p.opt(d, "is_active", bool, where, False),
            username=p.opt(d, "username", str, where),
            max_tasks=p.opt(d, "max_tasks", int, where),
            refresh_seconds=p.opt(d, "refresh_seconds", int, where),
            only_channels=p.opt(d, "only_channels", bool, where),
            op_enabled=p.opt(d, "op_enabled", bool, where),
            op_tasks=p.opt(d, "op_tasks", int, where),
            min_price=p.opt(d, "min_price", int, where),
            direct_task_links=p.opt(d, "direct_task_links", bool, where),
            smart_order=p.opt(d, "smart_order", bool, where),
            ownership_verified=p.opt(d, "ownership_verified", bool, where),
            moderation_reason=p.opt(d, "moderation_reason", str, where),
            excluded_topics=p.str_list(d, "excluded_topics", where),
            excluded_offers=p.str_list(d, "excluded_offers", where),
            api_key=p.opt(d, "api_key", str, where),
        )

    @classmethod
    def wrapped(cls, data: Any, where: str = "answer") -> FactoryBot:
        d = p.mapping(data, where)
        return cls.parse(d.get("bot"), where + ".bot")


@dataclass(frozen=True, kw_only=True)
class FactoryBotPage(BoostlyObject):
    bots: List[FactoryBot]
    total: int
    offset: int = 0
    limit: int = 20

    @classmethod
    def parse(cls, data: Any, where: str = "bots") -> FactoryBotPage:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            bots=p.items(d, "bots", FactoryBot.parse, where, required=True),
            total=p.req(d, "total", int, where),
            offset=p.opt(d, "offset", int, where, 0),
            limit=p.opt(d, "limit", int, where, 20),
        )


@dataclass(frozen=True, kw_only=True)
class ConnectResult(BoostlyObject):
    """``created`` true: a new bot, and ``api_key`` is its platform key (shown once: store it now)."""

    bot: FactoryBot
    created: bool

    @property
    def api_key(self) -> Optional[str]:
        return self.bot.api_key

    @classmethod
    def parse(cls, data: Any, where: str = "connect") -> ConnectResult:
        d = p.mapping(data, where)
        return cls(raw=d, bot=FactoryBot.parse(d.get("bot"), where + ".bot"), created=p.req(d, "created", bool, where))


@dataclass(frozen=True, kw_only=True)
class BotSource(BoostlyObject):
    """A task network of one bot: ``status`` and how many of its tasks were issued and confirmed."""

    id: str
    status: str
    title: Optional[str] = None
    issued: int = 0
    confirmed: int = 0

    @classmethod
    def parse(cls, data: Any, where: str = "source") -> BotSource:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            status=p.req(d, "status", str, where),
            title=p.opt(d, "title", str, where),
            issued=p.opt(d, "issued", int, where, 0),
            confirmed=p.opt(d, "confirmed", int, where, 0),
        )

    @staticmethod
    def parse_list(data: Any, where: str = "sources") -> List[BotSource]:
        return p.items(p.mapping(data, where), "sources", BotSource.parse, where, required=True)


@dataclass(frozen=True, kw_only=True)
class FactoryKey(BoostlyObject):
    """A new factory key (``blf_…``). Shown once; the previous key stops working."""

    factory_key: str = field(repr=False)

    @classmethod
    def parse(cls, data: Any, where: str = "factory_key") -> FactoryKey:
        d = p.mapping(data, where)
        return cls(raw=d, factory_key=p.req(d, "factory_key", str, where))


@dataclass(frozen=True, kw_only=True)
class FactoryKeyStatus(BoostlyObject):
    configured: bool

    @classmethod
    def parse(cls, data: Any, where: str = "factory_key") -> FactoryKeyStatus:
        d = p.mapping(data, where)
        return cls(raw=d, configured=p.req(d, "configured", bool, where))


@dataclass(frozen=True, kw_only=True)
class ApiKey(BoostlyObject):
    """A new platform key of one bot. Shown once; the previous key stops working at once."""

    api_key: str = field(repr=False)

    @classmethod
    def parse(cls, data: Any, where: str = "api_key") -> ApiKey:
        d = p.mapping(data, where)
        return cls(raw=d, api_key=p.req(d, "api_key", str, where))


# ── Advertiser API (the personal API key) ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, kw_only=True)
class Balance(BoostlyObject):
    """Account balance in minor units (1/10000 USD). Only ``available_minor`` can be spent or transferred."""

    available_minor: int
    campaign_reserved_minor: int = 0
    withdrawal_reserved_minor: int = 0
    held_minor: int = 0
    debt_minor: int = 0
    bonus_minor: int = 0
    currency: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "balance") -> Balance:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            available_minor=p.req(d, "available_minor", int, where),
            campaign_reserved_minor=p.opt(d, "campaign_reserved_minor", int, where, 0),
            withdrawal_reserved_minor=p.opt(d, "withdrawal_reserved_minor", int, where, 0),
            held_minor=p.opt(d, "held_minor", int, where, 0),
            debt_minor=p.opt(d, "debt_minor", int, where, 0),
            bonus_minor=p.opt(d, "bonus_minor", int, where, 0),
            currency=p.opt(d, "currency", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class TransferRecipient(BoostlyObject):
    telegram_id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    available_minor: Optional[int] = None

    @classmethod
    def parse(cls, data: Any, where: str = "recipient") -> TransferRecipient:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            telegram_id=p.req(d, "telegram_id", int, where),
            username=p.opt(d, "username", str, where),
            first_name=p.opt(d, "first_name", str, where),
            available_minor=p.opt(d, "available_minor", int, where),
        )


@dataclass(frozen=True, kw_only=True)
class Transfer(BoostlyObject):
    journal_id: int
    amount_minor: int

    @classmethod
    def parse(cls, data: Any, where: str = "transfer") -> Transfer:
        d = p.mapping(data, where)
        return cls(
            raw=d, journal_id=p.req(d, "journal_id", int, where), amount_minor=p.req(d, "amount_minor", int, where)
        )


@dataclass(frozen=True, kw_only=True)
class HistoryEntry(BoostlyObject):
    """One balance operation. ``delta_minor`` is negative for spending (API field ``delta``)."""

    id: int
    kind: str
    delta_minor: int
    created_at: Optional[str] = None
    reference: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "entry") -> HistoryEntry:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", int, where),
            kind=p.req(d, "kind", str, where),
            delta_minor=p.req(d, "delta", int, where),
            created_at=p.opt(d, "created_at", str, where),
            reference=p.opt(d, "reference", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class PriceTier(BoostlyObject):
    tier: int
    price_minor: int
    name: Optional[str] = None
    note: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, where: str = "tier") -> PriceTier:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            tier=p.req(d, "tier", int, where),
            price_minor=p.req(d, "price_minor", int, where),
            name=p.opt(d, "name", str, where),
            note=p.opt(d, "note", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class Audience(BoostlyObject):
    multiplier: float
    extra_minor: int
    title: str

    @classmethod
    def parse(cls, data: Any, where: str = "audience") -> Audience:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            multiplier=p.req(d, "multiplier", float, where),
            extra_minor=p.req(d, "extra_minor", int, where),
            title=p.req(d, "title", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class CampaignProtection(BoostlyObject):
    freeze_hours: int
    unsubscribe_check_days: int
    refund: str

    @classmethod
    def parse(cls, data: Any, where: str = "protection") -> CampaignProtection:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            freeze_hours=p.req(d, "freeze_hours", int, where),
            unsubscribe_check_days=p.req(d, "unsubscribe_check_days", int, where),
            refund=p.req(d, "refund", str, where),
        )


@dataclass(frozen=True, kw_only=True)
class CampaignsMeta(BoostlyObject):
    """Campaign kinds, price tiers, audiences and limits: ask before creating a campaign."""

    price_tiers: List[PriceTier]
    kinds: Dict[str, str] = field(default_factory=dict)
    min_price_minor: Optional[int] = None
    limit_max: Optional[int] = None
    folder_price_tiers: List[PriceTier] = field(default_factory=list)
    min_price_minor_by_kind: Dict[str, int] = field(default_factory=dict)
    audiences: Dict[str, Audience] = field(default_factory=dict)
    protection: Optional[CampaignProtection] = None

    @classmethod
    def parse(cls, data: Any, where: str = "campaigns_meta") -> CampaignsMeta:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            price_tiers=p.items(d, "price_tiers", PriceTier.parse, where, required=True),
            kinds=p.str_map(d, "kinds", where),
            min_price_minor=p.opt(d, "min_price_minor", int, where),
            limit_max=p.opt(d, "limit_max", int, where),
            folder_price_tiers=p.items(d, "folder_price_tiers", PriceTier.parse, where),
            min_price_minor_by_kind={
                k: p.req(d["min_price_minor_by_kind"], k, int, where + ".min_price_minor_by_kind")
                for k in p.opt(d, "min_price_minor_by_kind", dict, where, {})
            },
            audiences={
                k: Audience.parse(v, where + ".audiences." + k)
                for k, v in p.opt(d, "audiences", dict, where, {}).items()
            },
            protection=CampaignProtection.parse(d["protection"], where + ".protection")
            if d.get("protection") is not None
            else None,
        )


@dataclass(frozen=True, kw_only=True)
class CampaignDay(BoostlyObject):
    day: str
    completed: int = 0
    spent_minor: int = 0

    @classmethod
    def parse(cls, data: Any, where: str = "day") -> CampaignDay:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            day=p.req(d, "day", str, where),
            completed=p.opt(d, "completed", int, where, 0),
            spent_minor=p.opt(d, "spent_minor", int, where, 0),
        )


@dataclass(frozen=True, kw_only=True)
class Campaign(BoostlyObject):
    """An advertising campaign. Money fields are minor units; API names ``price``, ``budget``, ``spent``."""

    id: str
    status: str
    kind: Optional[str] = None
    title: Optional[str] = None
    topic: Optional[str] = None
    link: Optional[str] = None
    audience: Optional[str] = None
    tier: Optional[int] = None
    price_minor: Optional[int] = None
    budget_minor: Optional[int] = None
    spent_minor: Optional[int] = None
    left_minor: Optional[int] = None
    limit_total: Optional[int] = None
    daily_limit: Optional[int] = None
    completed: int = 0
    issued: int = 0
    on_hold: int = 0
    reverted: int = 0
    moderation_reason: Optional[str] = None
    today: Optional[int] = None
    last_7_days: List[CampaignDay] = field(default_factory=list)

    @classmethod
    def parse(cls, data: Any, where: str = "campaign") -> Campaign:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            status=p.req(d, "status", str, where),
            kind=p.opt(d, "kind", str, where),
            title=p.opt(d, "title", str, where),
            topic=p.opt(d, "topic", str, where),
            link=p.opt(d, "link", str, where),
            audience=p.opt(d, "audience", str, where),
            tier=p.opt(d, "tier", int, where),
            price_minor=p.opt(d, "price", int, where),
            budget_minor=p.opt(d, "budget", int, where),
            spent_minor=p.opt(d, "spent", int, where),
            left_minor=p.opt(d, "left_minor", int, where),
            limit_total=p.opt(d, "limit_total", int, where),
            daily_limit=p.opt(d, "daily_limit", int, where),
            completed=p.opt(d, "completed", int, where, 0),
            issued=p.opt(d, "issued", int, where, 0),
            on_hold=p.opt(d, "on_hold", int, where, 0),
            reverted=p.opt(d, "reverted", int, where, 0),
            moderation_reason=p.opt(d, "moderation_reason", str, where),
            today=p.opt(d, "today", int, where),
            last_7_days=p.items(d, "last_7_days", CampaignDay.parse, where),
        )

    @staticmethod
    def parse_list(data: Any, where: str = "campaigns") -> List[Campaign]:
        return p.items(p.mapping(data, where), "campaigns", Campaign.parse, where, required=True)


@dataclass(frozen=True, kw_only=True)
class CampaignCreated(BoostlyObject):
    """``status`` is ``pending`` (sent to moderation) or ``draft``."""

    id: str
    status: str

    @classmethod
    def parse(cls, data: Any, where: str = "campaign") -> CampaignCreated:
        d = p.mapping(data, where)
        return cls(raw=d, id=p.req(d, "id", str, where), status=p.req(d, "status", str, where))


@dataclass(frozen=True, kw_only=True)
class CampaignFunding(BoostlyObject):
    status: str
    budget_minor: int
    spent_minor: int

    @classmethod
    def parse(cls, data: Any, where: str = "fund") -> CampaignFunding:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            status=p.req(d, "status", str, where),
            budget_minor=p.req(d, "budget_minor", int, where),
            spent_minor=p.req(d, "spent_minor", int, where),
        )


@dataclass(frozen=True, kw_only=True)
class CatalogItem(BoostlyObject):
    """A bot or chat of the catalog. ``formats``: ``subs`` (tasks), ``shows`` (impressions), ``mailings``."""

    id: str
    username: str = ""
    kind: Optional[str] = None
    category: Optional[str] = None
    formats: List[str] = field(default_factory=list)
    audience: int = 0
    verified: bool = False
    price_cpm: Optional[int] = None

    @classmethod
    def parse(cls, data: Any, where: str = "item") -> CatalogItem:
        d = p.mapping(data, where)
        return cls(
            raw=d,
            id=p.req(d, "id", str, where),
            username=p.opt(d, "username", str, where, ""),
            kind=p.opt(d, "kind", str, where),
            category=p.opt(d, "category", str, where),
            formats=p.str_list(d, "formats", where),
            audience=p.opt(d, "audience", int, where, 0),
            verified=p.opt(d, "verified", bool, where, False),
            price_cpm=p.opt(d, "price_cpm", int, where),
        )

    @staticmethod
    def parse_list(data: Any, where: str = "catalog") -> List[CatalogItem]:
        return p.items(p.mapping(data, where), "items", CatalogItem.parse, where, required=True)


@dataclass(frozen=True, kw_only=True)
class Status(BoostlyObject):
    """A short answer with a ``status`` (``deleted``, ``updated``, ``active``, ``paused``, ``closing``, ``closed``…)."""

    status: str

    @classmethod
    def parse(cls, data: Any, where: str = "answer") -> Status:
        d = p.mapping(data, where)
        return cls(raw=d, status=p.req(d, "status", str, where))
