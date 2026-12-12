"""Every public Boostly API method, described once as a :class:`Call`.

The sync and async clients only execute these descriptions, so both always send exactly the same requests.
``safe=True`` marks requests the SDK may repeat by itself: repeating them cannot change anything twice.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import models as m
from ._transport import Call, bot_id, idempotency_key, path_id, provider_id, telegram_id
from .money import check_amount

MAX_BATCH = 30  # POST /v1/tasks/check takes up to 30 task ids
MAX_EXCLUDE = 50  # GET /v1/tasks reads at most 50 excluded ids
TASK_KINDS = ("channel", "bot", "link")
GENDERS = ("male", "female")
BOT_STATUSES = ("pending", "active", "disabled", "rejected")
BOT_ACTIVITY = ("online", "idle", "no_requests")
CAMPAIGN_KINDS = ("channel", "bot", "link", "folder")
AUDIENCES = ("all", "premium", "ru")
CAMPAIGN_STATES = ("active", "paused", "closed")
_AGE = re.compile(r"^(?:[1-9][0-9]?|c[1-6])$")
_PLATFORM = re.compile(r"^[0-9a-f]{32}$")
_RECIPIENT = re.compile(r"^(?:[0-9]{1,16}|@?[A-Za-z][A-Za-z0-9_]{2,31})$")


# ── argument checks (mirror the API's own limits, so a bad call fails before any network request) ──────────────


def _text(value: Any, name: str, max_length: int, min_length: int = 0) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not min_length <= len(value) <= max_length:
        raise ValueError(f"{name} must be {min_length}-{max_length} characters")
    return value


def _choice(value: Any, name: str, allowed: Sequence[str]) -> str:
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}")
    return value  # type: ignore[no-any-return]


def _int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def _bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be True or False")
    return value


def _platforms(values: Iterable[str], name: str, min_items: int) -> List[str]:
    if isinstance(values, (str, bytes)):
        raise TypeError(f"{name} must be a list of platform ids, not a single string")
    items = list(values)
    if not min_items <= len(items) <= 100:
        raise ValueError(f"{name} must hold {min_items}-100 platform ids")
    for item in items:
        if not isinstance(item, str) or not _PLATFORM.match(item):
            raise ValueError(f"{name} must hold 32-character platform ids (CatalogItem.id)")
    return items


def _profile(
    user_id: int,
    language_code: Optional[str],
    first_name: Optional[str],
    username: Optional[str],
    is_premium: Optional[bool],
) -> Dict[str, Any]:
    params: Dict[str, Any] = {"telegram_user_id": telegram_id(user_id)}
    if language_code:
        params["language_code"] = _text(language_code, "language_code", 16)
    if first_name:
        params["first_name"] = _text(first_name, "first_name", 128)
    if username:
        params["username"] = _text(username, "username", 64)
    if is_premium is not None:
        params["is_premium"] = "true" if _bool(is_premium, "is_premium") else "false"
    return params


def _ids(task_ids: Iterable[str]) -> List[str]:
    if isinstance(task_ids, (str, bytes)):
        raise TypeError("task_ids must be a list of ids, not a single string")
    ids: List[str] = []
    for value in task_ids:
        if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value) or len(str(value)) > 256:
            raise ValueError("every task id must be a non-empty string")
        ids.append(str(value))
    return list(dict.fromkeys(ids))


def task_chunks(task_ids: Iterable[str]) -> List[List[str]]:
    ids = _ids(task_ids)
    return [ids[i : i + MAX_BATCH] for i in range(0, len(ids), MAX_BATCH)]


# ── Platform API (/v1, platform key) ─────────────────────────────────────────────────────────────────────────


def tasks(
    user_id: int,
    *,
    language_code: Optional[str] = None,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
    is_premium: Optional[bool] = None,
    gender: Optional[str] = None,
    age: Optional[str | int] = None,
    limit: Optional[int] = None,
    kind: Optional[str] = None,
    exclude: Optional[Iterable[str]] = None,
    init_data: Optional[str] = None,
) -> Call[m.TaskList]:
    params = _profile(user_id, language_code, first_name, username, is_premium)
    if gender is not None:
        params["gender"] = _choice(gender, "gender", GENDERS)
    if age is not None:
        text = str(age) if isinstance(age, int) and not isinstance(age, bool) else age
        if not isinstance(text, str) or not _AGE.match(text):
            raise ValueError("age must be years 1-99 or an age group c1…c6")
        params["age"] = text
    if limit is not None:
        params["limit"] = _int(limit, "limit", 1, 30)
    if kind is not None:
        params["kind"] = _choice(kind, "kind", TASK_KINDS)
    if exclude is not None:
        excluded: List[str] = []
        length = 0
        for item in _ids(exclude)[:MAX_EXCLUDE]:
            size = len(item) + bool(excluded)
            if length + size > 2000:
                break  # keep whole ids and preserve the caller\'s priority order
            excluded.append(item)
            length += size
        if excluded:
            params["exclude"] = ",".join(excluded)
    headers = {}
    if init_data is not None:
        headers["X-Telegram-Init-Data"] = _text(init_data, "init_data", 8192, 1)
    return Call("GET", "/v1/tasks", m.TaskList.parse, params=params, headers=headers, safe=True)


def check(user_id: int, task_id: str) -> Call[m.CheckResult]:
    return Call(
        "POST",
        f"/v1/tasks/{path_id(task_id, 'task_id')}/check",
        m.CheckResult.parse,
        json={"telegram_user_id": telegram_id(user_id)},
        safe=False,  # avoid multiplying in-flight verification requests
    )


def check_batch(user_id: int, task_ids: List[str]) -> Call[m.BatchCheckResult]:
    return Call(
        "POST",
        "/v1/tasks/check",
        m.BatchCheckResult.parse,
        json={"telegram_user_id": telegram_id(user_id), "task_ids": task_ids},
        safe=False,  # avoid multiplying in-flight verification requests
    )


def gate(
    user_id: int,
    *,
    language_code: Optional[str] = None,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
    is_premium: Optional[bool] = None,
) -> Call[m.GateResult]:
    return Call(
        "GET",
        "/v1/gate",
        m.GateResult.parse,
        params=_profile(user_id, language_code, first_name, username, is_premium),
        safe=True,
    )


def gate_check(user_id: int) -> Call[m.GateResult]:
    return Call(
        "POST", "/v1/gate/check", m.GateResult.parse, json={"telegram_user_id": telegram_id(user_id)}, safe=True
    )


def show_ad(
    user_id: int, *, language_code: Optional[str] = None, is_premium: Optional[bool] = None
) -> Call[m.AdShowResult]:
    body: Dict[str, Any] = {"telegram_user_id": telegram_id(user_id)}
    if language_code:
        body["language_code"] = _text(language_code, "language_code", 16)
    if is_premium is not None:
        body["is_premium"] = _bool(is_premium, "is_premium")
    # Never repeated automatically: a repeat could send the user a second ad.
    return Call("POST", "/v1/ads/show", m.AdShowResult.parse, json=body)


def _event_list(data: Any) -> List[m.Event]:
    from . import _parse

    return [m.Event.parse(item, f"events[{i}]") for i, item in enumerate(_parse.sequence(data, "events"))]


def events(after_sequence: int = 0) -> Call[List[m.Event]]:
    return Call(
        "GET",
        "/v1/events",
        _event_list,
        params={"after_sequence": _int(after_sequence, "after_sequence", 0, 2**62)},
        safe=True,
    )


def set_webhook(url: str) -> Call[m.WebhookConfig]:
    _text(url, "url", 500, 12)
    if not url.startswith("https://"):
        raise ValueError("webhook url must be an https:// address with a domain name")
    return Call("PUT", "/v1/webhook", m.WebhookConfig.parse, json={"url": url})


def webhook_status() -> Call[m.WebhookStatus]:
    return Call("GET", "/v1/webhook", m.WebhookStatus.parse, safe=True)


def delete_webhook() -> Call[m.WebhookConfig]:
    return Call("DELETE", "/v1/webhook", m.WebhookConfig.parse, safe=True)


def test_webhook() -> Call[m.WebhookTestResult]:
    return Call("POST", "/v1/webhook/test", m.WebhookTestResult.parse)


def sandbox_run(send_webhook: bool = False) -> Call[Dict[str, Any]]:
    """Run non-crediting integration fixtures; optional webhook delivery is never retried."""
    from . import _parse

    return Call(
        "POST",
        "/v1/sandbox/run",
        lambda data: dict(_parse.mapping(data, "sandbox")),
        params={"send_webhook": _bool(send_webhook, "send_webhook")},
    )


def webhook_history() -> Call[List[Dict[str, Any]]]:
    from . import _parse

    return Call(
        "GET",
        "/v1/webhook/history",
        lambda data: _parse.items(
            _parse.mapping(data, "history"), "items", lambda v, w: dict(_parse.mapping(v, w)), "history", required=True
        ),
        safe=True,
    )


def webhook_replay(sequence: int) -> Call[Dict[str, Any]]:
    from . import _parse

    return Call(
        "POST",
        f"/v1/webhook/replay/{_int(sequence, 'sequence', 1, 2**62)}",
        lambda data: dict(_parse.mapping(data, "replay")),
    )


def self_test() -> Call[m.SelfTest]:
    return Call("GET", "/v1/self-test", m.SelfTest.parse, safe=True)


def child_stats() -> Call[m.BotStats]:
    return Call("GET", "/v1/factory/child/stats", m.BotStats.parse, safe=True)


# ── Bot factory (/v1/factory, factory key) ───────────────────────────────────────────────────────────────────


def _bot_settings(
    max_tasks: Optional[int],
    refresh_seconds: Optional[int],
    only_channels: Optional[bool],
    op_tasks: Optional[int],
    op_enabled: Optional[bool],
    min_price: Optional[int],
    excluded_topics: Optional[Sequence[str]],
    excluded_offers: Optional[Sequence[str]],
    direct_task_links: Optional[bool],
    smart_order: Optional[bool],
) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    if max_tasks is not None:
        body["max_tasks"] = _int(max_tasks, "max_tasks", 1, 30)
    if refresh_seconds is not None:
        body["refresh_seconds"] = _int(refresh_seconds, "refresh_seconds", 60, 604800)
    if only_channels is not None:
        body["only_channels"] = _bool(only_channels, "only_channels")
    if op_tasks is not None:
        body["op_tasks"] = _int(op_tasks, "op_tasks", 1, 10)
    if op_enabled is not None:
        body["op_enabled"] = _bool(op_enabled, "op_enabled")
    if min_price is not None:
        body["min_price"] = _int(min_price, "min_price", 0, 10**8)
    for name, values in (("excluded_topics", excluded_topics), ("excluded_offers", excluded_offers)):
        if values is not None:
            if isinstance(values, (str, bytes)) or not all(isinstance(v, str) for v in values):
                raise TypeError(f"{name} must be a list of strings")
            if len(values) > 100:
                raise ValueError(f"{name} holds at most 100 items")
            body[name] = list(values)
    if direct_task_links is not None:
        body["direct_task_links"] = _bool(direct_task_links, "direct_task_links")
    if smart_order is not None:
        body["smart_order"] = _bool(smart_order, "smart_order")
    return body


def factory_bots(
    offset: int = 0, limit: int = 20, status: Optional[str] = None, activity: Optional[str] = None
) -> Call[m.FactoryBotPage]:
    params: Dict[str, Any] = {"offset": _int(offset, "offset", 0, 2**53), "limit": _int(limit, "limit", 1, 100)}
    if status is not None:
        params["status"] = _choice(status, "status", BOT_STATUSES)
    if activity is not None:
        params["activity"] = _choice(activity, "activity", BOT_ACTIVITY)
    return Call("GET", "/v1/factory/bots", m.FactoryBotPage.parse, params=params, safe=True)


def factory_connect(bot_token: str, consent: bool, settings: Dict[str, Any]) -> Call[m.ConnectResult]:
    if consent is not True:
        raise ValueError("consent=True is required: the bot owner agrees to the Boostly terms for this bot")
    _text(bot_token, "bot_token", 256, 1)
    if any(ch.isspace() for ch in bot_token):
        raise ValueError("bot_token must not contain spaces")
    # Not repeated automatically: if the answer is lost, the new bot's api_key would be lost with it.
    return Call(
        "POST", "/v1/factory/bots", m.ConnectResult.parse, json={"bot_token": bot_token, "consent": True, **settings}
    )


def factory_bot(bot: int) -> Call[m.FactoryBot]:
    return Call("GET", f"/v1/factory/bots/{bot_id(bot)}", m.FactoryBot.wrapped, safe=True)


def factory_update(bot: int, is_active: Optional[bool], settings: Dict[str, Any]) -> Call[m.FactoryBot]:
    body = dict(settings)
    if is_active is not None:
        body["is_active"] = _bool(is_active, "is_active")
    if not body:
        raise ValueError("nothing to update: pass is_active or a setting")
    return Call("PATCH", f"/v1/factory/bots/{bot_id(bot)}", m.FactoryBot.wrapped, json=body, safe=True)


def factory_sources(bot: int) -> Call[List[m.BotSource]]:
    return Call("GET", f"/v1/factory/bots/{bot_id(bot)}/sources", m.BotSource.parse_list, safe=True)


def factory_set_source(bot: int, provider: str, enabled: bool) -> Call[List[m.BotSource]]:
    return Call(
        "PATCH",
        f"/v1/factory/bots/{bot_id(bot)}/sources/{provider_id(provider)}",
        m.BotSource.parse_list,
        json={"enabled": _bool(enabled, "enabled")},
        safe=True,
    )


def factory_stats(bot: int) -> Call[m.BotStats]:
    return Call("GET", f"/v1/factory/bots/{bot_id(bot)}/stats", m.BotStats.parse, safe=True)


def factory_self_test(bot: int) -> Call[m.SelfTest]:
    return Call("GET", f"/v1/factory/bots/{bot_id(bot)}/self-test", m.SelfTest.parse, safe=True)


def factory_rotate_key(bot: int) -> Call[m.ApiKey]:
    return Call("POST", f"/v1/factory/bots/{bot_id(bot)}/api-key", m.ApiKey.parse)


# ── Advertiser API (personal key) ────────────────────────────────────────────────────────────────────────────


def balance() -> Call[m.Balance]:
    return Call("GET", "/balance", m.Balance.parse, safe=True)


def _history(data: Any) -> List[m.HistoryEntry]:
    from . import _parse

    return [m.HistoryEntry.parse(item, f"history[{i}]") for i, item in enumerate(_parse.sequence(data, "history"))]


def history() -> Call[List[m.HistoryEntry]]:
    return Call("GET", "/history", _history, safe=True)


def transfer_recipient(recipient: str | int) -> Call[m.TransferRecipient]:
    text = str(recipient) if isinstance(recipient, int) and not isinstance(recipient, bool) else recipient
    if not isinstance(text, str) or not _RECIPIENT.match(text.strip()):
        raise ValueError("recipient must be a Telegram ID or a @username")
    return Call(
        "GET", "/balance/transfer-recipient", m.TransferRecipient.parse, params={"recipient": text.strip()}, safe=True
    )


def transfer(recipient_telegram_id: int, amount_minor: int, key: Optional[str]) -> Call[m.Transfer]:
    return Call(
        "POST",
        "/balance/transfers",
        m.Transfer.parse,
        json={
            "recipient_telegram_id": telegram_id(recipient_telegram_id, "recipient_telegram_id"),
            "amount_minor": check_amount(amount_minor),
        },
        idempotency_key=idempotency_key(key),
    )


def campaigns_meta() -> Call[m.CampaignsMeta]:
    return Call("GET", "/campaigns/meta", m.CampaignsMeta.parse, safe=True)


def campaigns() -> Call[List[m.Campaign]]:
    return Call("GET", "/campaigns", m.Campaign.parse_list, safe=True)


def campaign(cid: str) -> Call[m.Campaign]:
    return Call("GET", f"/campaigns/{path_id(cid, 'campaign_id')}", m.Campaign.parse, safe=True)


def create_campaign(
    *,
    kind: str,
    price_minor: int,
    budget_minor: Optional[int],
    limit_total: Optional[int],
    title: Optional[str],
    topic: Optional[str],
    channel_ref: Optional[str],
    channel_id: Optional[int],
    link: Optional[str],
    bot_token: Optional[str],
    bot_link: Optional[str],
    audience: Optional[str],
    draft: bool,
    only_platforms: Optional[Iterable[str]],
    key: Optional[str],
) -> Call[m.CampaignCreated]:
    body: Dict[str, Any] = {
        "kind": _choice(kind, "kind", CAMPAIGN_KINDS),
        "price_minor": check_amount(price_minor, "price_minor"),
    }
    if not _bool(draft, "draft") and (budget_minor is None or limit_total is None):
        raise ValueError("budget_minor and limit_total are required unless draft=True")
    if budget_minor is not None:
        body["budget_minor"] = check_amount(budget_minor, "budget_minor")
    if limit_total is not None:
        body["limit_total"] = _int(limit_total, "limit_total", 1, 10_000_000)
    if draft:
        body["draft"] = True
    if title is not None:
        body["title"] = _text(title, "title", 120, 1)
    if topic is not None:
        body["topic"] = _text(topic, "topic", 60)
    if audience is not None:
        body["audience"] = _choice(audience, "audience", AUDIENCES)
    if kind in ("channel", "folder"):
        if channel_id is not None:
            if isinstance(channel_id, bool) or not isinstance(channel_id, int) or channel_id >= 0:
                raise ValueError("channel_id must be a negative Telegram chat id")
            body["channel_id"] = channel_id
        if channel_ref is not None:
            body["channel_ref"] = _text(channel_ref, "channel_ref", 160, 4)
        if (channel_id is None) == (channel_ref is None):
            raise ValueError("pass exactly one of channel_ref or channel_id")
    if kind in ("link", "folder"):
        if link is None:
            raise ValueError(f"link is required for a {kind} campaign")
        body["link"] = _text(link, "link", 300, 8)
    if kind == "bot":
        if bot_token is None:
            raise ValueError("bot_token is required for a bot campaign")
        body["bot_token"] = _text(bot_token, "bot_token", 128, 20)
        if bot_link is not None:
            body["bot_link"] = _text(bot_link, "bot_link", 300, 8)
    if only_platforms is not None:
        body["only_platforms"] = _platforms(only_platforms, "only_platforms", 0)
    # Always sent with an Idempotency-Key, so a repeat by you cannot create a second campaign.
    return Call("POST", "/campaigns", m.CampaignCreated.parse, json=body, idempotency_key=idempotency_key(key))


def edit_campaign(
    cid: str,
    title: Optional[str],
    topic: Optional[str],
    price_minor: Optional[int],
    budget_minor: Optional[int] = None,
    limit_total: Optional[int] = None,
) -> Call[m.Status]:
    # PATCH /campaigns/{id} sets values (title, topic, price, budget, limit_total) on a campaign that is still on
    # moderation; its budget is not reserved yet, so repeating it moves no money.
    body: Dict[str, Any] = {}
    if title is not None:
        body["title"] = _text(title, "title", 120, 1)
    if topic is not None:
        body["topic"] = _text(topic, "topic", 60, 1)
    if price_minor is not None:
        body["price"] = check_amount(price_minor, "price_minor")
    if budget_minor is not None:
        body["budget"] = check_amount(budget_minor, "budget_minor")
    if limit_total is not None:
        body["limit_total"] = _int(limit_total, "limit_total", 1, 10_000_000)
    if not body:
        raise ValueError("nothing to change: pass title, topic, price_minor, budget_minor or limit_total")
    return Call("PATCH", f"/campaigns/{path_id(cid, 'campaign_id')}", m.Status.parse, json=body, safe=True)


def delete_campaign(cid: str) -> Call[m.Status]:
    return Call("DELETE", f"/campaigns/{path_id(cid, 'campaign_id')}", m.Status.parse)


def _platform_list(key: str) -> Any:
    from . import _parse

    def parse(data: Any) -> List[str]:
        return _parse.str_list(_parse.mapping(data, "answer"), key, "answer")

    return parse


def set_campaign_bots(cid: str, platforms: Iterable[str]) -> Call[List[str]]:
    return Call(
        "POST",
        f"/campaigns/{path_id(cid, 'campaign_id')}/bots",
        _platform_list("only_platforms"),
        json={"only_platforms": _platforms(platforms, "platform_ids", 0)},
        safe=True,
    )


def _daily_limit(data: Any) -> int:
    from . import _parse

    return _parse.req(_parse.mapping(data, "answer"), "daily_limit", int, "answer")


def spread_campaign(cid: str, days: int) -> Call[int]:
    return Call(
        "POST",
        f"/campaigns/{path_id(cid, 'campaign_id')}/spread",
        _daily_limit,
        json={"days": _int(days, "days", 1, 90)},
        safe=True,
    )


def fund_campaign(cid: str, amount_minor: int, key: Optional[str]) -> Call[m.CampaignFunding]:
    return Call(
        "POST",
        f"/campaigns/{path_id(cid, 'campaign_id')}/fund",
        m.CampaignFunding.parse,
        json={"amount_minor": check_amount(amount_minor)},
        idempotency_key=idempotency_key(key),
    )


def _link(data: Any) -> str:
    from . import _parse

    return _parse.opt(_parse.mapping(data, "answer"), "link", str, "answer", "")  # type: ignore[no-any-return]


def set_campaign_link(cid: str, link: str) -> Call[str]:
    return Call(
        "POST",
        f"/campaigns/{path_id(cid, 'campaign_id')}/link",
        _link,
        json={"link": _text(link, "link", 300)},
        safe=True,
    )


def set_campaign_state(cid: str, status: str) -> Call[m.Status]:
    # Not repeated automatically: closing returns the rest of the budget to the balance.
    return Call(
        "POST",
        f"/campaigns/{path_id(cid, 'campaign_id')}/state",
        m.Status.parse,
        json={"status": _choice(status, "status", CAMPAIGN_STATES)},
    )


def catalog() -> Call[List[m.CatalogItem]]:
    return Call("GET", "/catalog", m.CatalogItem.parse_list, safe=True)


def set_catalog_cart(platforms: Iterable[str]) -> Call[List[str]]:
    return Call(
        "POST",
        "/catalog/cart",
        _platform_list("platforms"),
        json={"platforms": _platforms(platforms, "platform_ids", 1)},
        safe=True,
    )


def factory_key_status() -> Call[m.FactoryKeyStatus]:
    return Call("GET", "/factory/key", m.FactoryKeyStatus.parse, safe=True)


def issue_factory_key() -> Call[m.FactoryKey]:
    return Call("POST", "/factory/key", m.FactoryKey.parse)


def revoke_factory_key() -> Call[None]:
    return Call("DELETE", "/factory/key", lambda data: None, safe=True, empty_ok=True)
