"""asyncio clients (aiogram, python-telegram-bot, FastAPI, aiohttp). Same methods as the sync clients."""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional, Sequence, TypeVar, Union

import httpx

from . import _endpoints as ep
from . import _transport as t
from . import models as m
from ._base import _Core
from .errors import BoostlyError
from .webhooks import parse_webhook, rewardable, verify_webhook

T = TypeVar("T")


class _AsyncClient(_Core):
    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: t.TimeoutTypes = None,
        retry: Union[t.RetryPolicy, int, bool, None] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        limits: Optional[httpx.Limits] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        super().__init__(
            api_key,
            base_url=base_url,
            timeout=timeout,
            retry=retry,
            user_agent=user_agent,
            has_client=http_client is not None,
        )
        if http_client is not None and not isinstance(http_client, httpx.AsyncClient):
            raise TypeError("http_client must be an httpx.AsyncClient (use the sync client for httpx.Client)")
        # TLS certificates are always verified by the client the SDK creates; redirects are never followed.
        self._http = http_client or httpx.AsyncClient(
            timeout=self._timeout, limits=limits or t.DEFAULT_LIMITS, follow_redirects=False
        )
        self._own = http_client is None
        self._closed = False

    # ── lifecycle ──

    async def close(self) -> None:
        """Close the connections (only those of a client the SDK created itself). Safe to call twice."""
        if self._own and not self._closed:
            self._closed = True
            await self._http.aclose()
        self._closed = True

    async def __aenter__(self: T) -> T:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    # ── execution ──

    async def _once(self, call: t.Call[T]) -> T:
        try:
            return await self._attempt(call)
        except BoostlyError as error:
            failure = t.detach(error, t.call_secrets(self._key, call))
        raise failure  # outside the except block: the httpx exception does not become its __context__

    async def _attempt(self, call: t.Call[T]) -> T:
        if self._closed:
            raise RuntimeError("this Boostly client is closed")
        request = self._build(self._http, call)
        try:
            response = await self._http.send(request, stream=True, follow_redirects=False)
        except httpx.TransportError as error:
            raise t.transport_error(error, call) from error
        try:
            if response.is_redirect or 300 <= response.status_code < 400:
                raise t.redirect_error(response, call, t.call_secrets(self._key, call))
            if self._content_length(response) > t.MAX_RESPONSE_BYTES:
                raise t.too_large(call)
            chunks, size = [], 0
            try:
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > t.MAX_RESPONSE_BYTES:
                        raise t.too_large(call)
                    chunks.append(chunk)
            except httpx.TransportError as error:
                raise t.transport_error(error, call) from error
            status, headers = response.status_code, response.headers
        finally:
            await response.aclose()
        return t.decode(status, b"".join(chunks), headers, call, t.call_secrets(self._key, call))  # type: ignore[no-any-return]

    async def _run(self, call: t.Call[T], retry: Optional[t.RetryPolicy] = None) -> T:
        policy = retry or self.retry
        attempt = 0
        while True:
            attempt += 1
            started = time.monotonic()
            try:
                result = await self._once(call)
            except BoostlyError as error:
                wait = t.should_retry(error, call, attempt, policy)
                t.log_result(
                    call, attempt, started, f"{error.code}" + (f", retry in {wait:.1f}s" if wait is not None else "")
                )
                if wait is None:
                    raise
                await asyncio.sleep(wait)
                continue
            t.log_result(call, attempt, started, "ok")
            return result


class AsyncBoostly(_AsyncClient):
    """Platform API of one bot: tasks, checks, mandatory subscription, events, webhooks, impressions.

    The key is the bot's platform key from the Boostly bot (or ``BOOSTLY_API_KEY``)::

        async with AsyncBoostly() as boostly:
            page = await boostly.tasks(user.id, language_code=user.language_code)
    """

    rewardable = staticmethod(rewardable)
    verify_webhook = staticmethod(verify_webhook)
    parse_webhook = staticmethod(parse_webhook)

    async def tasks(
        self,
        user_id: int,
        *,
        language_code: Optional[str] = None,
        first_name: Optional[str] = None,
        username: Optional[str] = None,
        is_premium: Optional[bool] = None,
        gender: Optional[str] = None,
        age: Optional[Union[str, int]] = None,
        limit: Optional[int] = None,
        kind: Optional[str] = None,
        exclude: Optional[Iterable[str]] = None,
        init_data: Optional[str] = None,
    ) -> m.TaskList:
        """Tasks for one user (``GET /v1/tasks``). Show each as a button: ``task.title`` → ``task.url`` as given."""
        return await self._run(
            ep.tasks(
                user_id,
                language_code=language_code,
                first_name=first_name,
                username=username,
                is_premium=is_premium,
                gender=gender,
                age=age,
                limit=limit,
                kind=kind,
                exclude=exclude,
                init_data=init_data,
            )
        )

    async def check(self, user_id: int, task_id: str) -> m.CheckResult:
        """The «Check» button of one task. Reward only when ``result.rewardable``, once per task id."""
        return await self._run(ep.check(user_id, task_id))

    async def check_many(self, user_id: int, task_ids: Iterable[str]) -> m.BatchCheckResult:
        """Check any number of tasks of one user (sent 30 at a time). ``confirmed_ids`` may be rewarded."""
        chunks = ep.task_chunks(task_ids)
        if not chunks:
            return m.BatchCheckResult.merge([])
        return m.BatchCheckResult.merge([await self._run(ep.check_batch(user_id, part)) for part in chunks])

    async def gate(
        self,
        user_id: int,
        *,
        language_code: Optional[str] = None,
        first_name: Optional[str] = None,
        username: Optional[str] = None,
        is_premium: Optional[bool] = None,
        fail_open: bool = True,
    ) -> m.GateResult:
        """Mandatory subscription: may this user use the bot now? Call before your normal answer.

        On any error of Boostly (network, timeout, limit, server error, a refused key, an unexpected answer) the user
        is let through (``access=True, fail_open=True``), as the API asks; errors that will not pass by themselves are
        logged as warnings. ``fail_open=False`` raises instead. Not retried, so
        your bot never waits for it longer than one timeout.
        """
        try:
            return await self._run(
                ep.gate(
                    user_id,
                    language_code=language_code,
                    first_name=first_name,
                    username=username,
                    is_premium=is_premium,
                ),
                retry=t.NO_RETRY,
            )
        except BoostlyError as error:
            if not fail_open:
                raise
            # The API asks to keep access on any error, 429 or timeout: the bot stays usable. An error that will not
            # pass by itself (a wrong key, an unexpected answer) is logged so it does not go unnoticed.
            if not error.retryable:
                t.logger.warning("GET /v1/gate failed (%s, HTTP %s): user let through", error.code, error.status)
            return m.GateResult.opened()

    async def gate_check(self, user_id: int) -> m.GateResult:
        """The «Check» button of the mandatory subscription."""
        return await self._run(ep.gate_check(user_id))

    async def show_ad(
        self, user_id: int, *, language_code: Optional[str] = None, is_premium: Optional[bool] = None
    ) -> m.AdShowResult:
        """Impressions: ask Boostly to send an ad after your bot answered. Never repeated automatically."""
        return await self._run(ep.show_ad(user_id, language_code=language_code, is_premium=is_premium))

    async def events(self, after_sequence: int = 0) -> List[m.Event]:
        """Up to 100 events after ``after_sequence``. Store the last processed sequence; deduplicate by id."""
        return await self._run(ep.events(after_sequence))

    async def iter_events(self, after_sequence: int = 0) -> AsyncIterator[m.Event]:
        """All events after ``after_sequence``, page by page, until none are left."""
        while True:
            page = await self.events(after_sequence)
            if not page:
                return
            for event in page:
                yield event
            if page[-1].sequence <= after_sequence:
                return  # a server that does not move forward must not make this loop forever
            after_sequence = page[-1].sequence

    async def set_webhook(self, url: str) -> m.WebhookConfig:
        """Send events to your HTTPS address. Store the returned ``webhook_secret`` (new on every call)."""
        return await self._run(ep.set_webhook(url))

    async def webhook_status(self) -> m.WebhookStatus:
        return await self._run(ep.webhook_status())

    async def delete_webhook(self) -> m.WebhookConfig:
        return await self._run(ep.delete_webhook())

    async def test_webhook(self) -> m.WebhookTestResult:
        """Send a ``webhook.test`` event to the address and report whether it answered 2xx."""
        return await self._run(ep.test_webhook())

    async def sandbox_run(self, *, send_webhook: bool = False) -> Dict[str, Any]:
        """Run test fixtures without real task credit; optionally send a test webhook."""
        return await self._run(ep.sandbox_run(send_webhook))

    async def webhook_history(self) -> List[Dict[str, Any]]:
        """Recent manual webhook deliveries."""
        return await self._run(ep.webhook_history())

    async def webhook_replay(self, sequence: int) -> Dict[str, Any]:
        """Replay a recorded event with its original ID, without automatic retries."""
        return await self._run(ep.webhook_replay(sequence))

    async def self_test(self) -> m.SelfTest:
        """How ready the integration is, in percent, and what to fix."""
        return await self._run(ep.self_test())

    async def stats(self) -> m.BotStats:
        """Earnings, holds and completed tasks of this bot (a Telegram bot platform)."""
        return await self._run(ep.child_stats())


class AsyncBoostlyFactory(_AsyncClient):
    """Bot factory: connect and manage many bots with one factory key (``blf_…``, or ``BOOSTLY_FACTORY_KEY``)."""

    _key_env = "BOOSTLY_FACTORY_KEY"
    _key_name = "factory_key"

    async def bots(
        self, *, offset: int = 0, limit: int = 20, status: Optional[str] = None, activity: Optional[str] = None
    ) -> m.FactoryBotPage:
        """One page of your bots. ``status``: pending, active, disabled, rejected; ``activity``: online, idle,
        no_requests."""
        return await self._run(ep.factory_bots(offset, limit, status, activity))

    async def iter_bots(
        self, *, status: Optional[str] = None, activity: Optional[str] = None, page_size: int = 100
    ) -> AsyncIterator[m.FactoryBot]:
        """All your bots, page by page."""
        offset = 0
        while True:
            page = await self.bots(offset=offset, limit=page_size, status=status, activity=activity)
            for bot in page.bots:
                yield bot
            offset += len(page.bots)
            if not page.bots or offset >= page.total:
                return

    async def connect(
        self,
        bot_token: str,
        *,
        consent: bool,
        max_tasks: Optional[int] = None,
        refresh_seconds: Optional[int] = None,
        only_channels: Optional[bool] = None,
        op_tasks: Optional[int] = None,
        op_enabled: Optional[bool] = None,
        min_price: Optional[int] = None,
        excluded_topics: Optional[Sequence[str]] = None,
        excluded_offers: Optional[Sequence[str]] = None,
        direct_task_links: Optional[bool] = None,
        smart_order: Optional[bool] = None,
    ) -> m.ConnectResult:
        """Connect a bot by its BotFather token, or update the token of a connected one.

        ``consent=True`` confirms the bot owner accepts the Boostly terms for this bot. A new bot comes back with
        ``api_key`` (shown once). Not repeated automatically; if the answer is lost, look the bot up with
        :meth:`bot` and issue a key with :meth:`rotate_key`.
        """
        settings = ep._bot_settings(
            max_tasks,
            refresh_seconds,
            only_channels,
            op_tasks,
            op_enabled,
            min_price,
            excluded_topics,
            excluded_offers,
            direct_task_links,
            smart_order,
        )
        return await self._run(ep.factory_connect(bot_token, consent, settings))

    async def bot(self, bot_id: int) -> m.FactoryBot:
        """One bot by its Telegram ID."""
        return await self._run(ep.factory_bot(bot_id))

    async def update(
        self,
        bot_id: int,
        *,
        is_active: Optional[bool] = None,
        max_tasks: Optional[int] = None,
        refresh_seconds: Optional[int] = None,
        only_channels: Optional[bool] = None,
        op_tasks: Optional[int] = None,
        op_enabled: Optional[bool] = None,
        min_price: Optional[int] = None,
        excluded_topics: Optional[Sequence[str]] = None,
        excluded_offers: Optional[Sequence[str]] = None,
        direct_task_links: Optional[bool] = None,
        smart_order: Optional[bool] = None,
    ) -> m.FactoryBot:
        """Change settings, or pause (``is_active=False``) and resume the tasks of one bot."""
        settings = ep._bot_settings(
            max_tasks,
            refresh_seconds,
            only_channels,
            op_tasks,
            op_enabled,
            min_price,
            excluded_topics,
            excluded_offers,
            direct_task_links,
            smart_order,
        )
        return await self._run(ep.factory_update(bot_id, is_active, settings))

    async def bot_sources(self, bot_id: int) -> List[m.BotSource]:
        """Task networks of one bot and their state."""
        return await self._run(ep.factory_sources(bot_id))

    async def set_bot_source(self, bot_id: int, provider: str, enabled: bool) -> List[m.BotSource]:
        """Stop or resume one network's new tasks on a bot; tasks already given can still be checked."""
        return await self._run(ep.factory_set_source(bot_id, provider, enabled))

    async def bot_stats(self, bot_id: int) -> m.BotStats:
        return await self._run(ep.factory_stats(bot_id))

    async def bot_self_test(self, bot_id: int) -> m.SelfTest:
        return await self._run(ep.factory_self_test(bot_id))

    async def rotate_key(self, bot_id: int) -> m.ApiKey:
        """A new platform key for one bot; the old one stops working at once. Not repeated automatically."""
        return await self._run(ep.factory_rotate_key(bot_id))


class AsyncBoostlyAdvertiser(_AsyncClient):
    """Advertiser API: balance, campaigns, catalog. The key is your personal API key (``/api_key`` in the Boostly
    bot, or ``BOOSTLY_ADVERTISER_KEY``). It controls your whole account, money included: keep it on a server."""

    _key_env = "BOOSTLY_ADVERTISER_KEY"
    _key_name = "api_key"

    async def balance(self) -> m.Balance:
        return await self._run(ep.balance())

    async def history(self) -> List[m.HistoryEntry]:
        """Deposits, campaign spending, earnings and withdrawals."""
        return await self._run(ep.history())

    async def transfer_recipient(self, recipient: Union[str, int]) -> m.TransferRecipient:
        """Look up a transfer recipient by Telegram ID or @username before sending money."""
        return await self._run(ep.transfer_recipient(recipient))

    async def transfer(
        self, recipient_telegram_id: int, amount_minor: int, *, idempotency_key: Optional[str] = None
    ) -> m.Transfer:
        """Send money from the available balance to another Boostly user.

        Never repeated automatically. An ``Idempotency-Key`` is always sent (generated if you pass none); on a
        network error repeat the call with ``idempotency_key=error.idempotency_key``: Boostly then returns the
        first result instead of sending the money twice.
        """
        return await self._run(ep.transfer(recipient_telegram_id, amount_minor, idempotency_key))

    async def campaigns_meta(self) -> m.CampaignsMeta:
        """Campaign kinds, price tiers, audiences and limits. Ask before creating a campaign."""
        return await self._run(ep.campaigns_meta())

    async def campaigns(self) -> List[m.Campaign]:
        """All campaigns of the account, newest first."""
        return await self._run(ep.campaigns())

    async def campaign(self, campaign_id: str) -> m.Campaign:
        """One campaign with today's count and the last 7 days."""
        return await self._run(ep.campaign(campaign_id))

    async def create_campaign(
        self,
        *,
        kind: str = "channel",
        price_minor: int,
        budget_minor: Optional[int] = None,
        limit_total: Optional[int] = None,
        title: Optional[str] = None,
        topic: Optional[str] = None,
        channel_ref: Optional[str] = None,
        channel_id: Optional[int] = None,
        link: Optional[str] = None,
        bot_token: Optional[str] = None,
        bot_link: Optional[str] = None,
        audience: Optional[str] = None,
        draft: bool = False,
        only_platforms: Optional[Iterable[str]] = None,
        idempotency_key: Optional[str] = None,
    ) -> m.CampaignCreated:
        """Create a campaign; it goes to moderation, and the budget is reserved when it is approved.

        Never repeated automatically and always sent with an ``Idempotency-Key``: repeat with
        ``idempotency_key=error.idempotency_key`` after a network error to get the same campaign, not a second one.
        """
        return await self._run(
            ep.create_campaign(
                kind=kind,
                price_minor=price_minor,
                budget_minor=budget_minor,
                limit_total=limit_total,
                title=title,
                topic=topic,
                channel_ref=channel_ref,
                channel_id=channel_id,
                link=link,
                bot_token=bot_token,
                bot_link=bot_link,
                audience=audience,
                draft=draft,
                only_platforms=only_platforms,
                key=idempotency_key,
            )
        )

    async def edit_campaign(
        self,
        campaign_id: str,
        *,
        title: Optional[str] = None,
        topic: Optional[str] = None,
        price_minor: Optional[int] = None,
        budget_minor: Optional[int] = None,
        limit_total: Optional[int] = None,
    ) -> m.Status:
        """Change a campaign before moderation: title, topic, price, budget, limit. No money moves."""
        return await self._run(ep.edit_campaign(campaign_id, title, topic, price_minor, budget_minor, limit_total))

    async def delete_campaign(self, campaign_id: str) -> m.Status:
        """Delete a campaign on moderation or rejected (no money moves)."""
        return await self._run(ep.delete_campaign(campaign_id))

    async def set_campaign_bots(self, campaign_id: str, platform_ids: Iterable[str]) -> List[str]:
        """Show the campaign only in these catalog bots and chats; an empty list means everywhere."""
        return await self._run(ep.set_campaign_bots(campaign_id, platform_ids))

    async def spread_campaign(self, campaign_id: str, days: int) -> int:
        """Set the daily limit so the rest is bought over ``days`` days. Returns the daily limit."""
        return await self._run(ep.spread_campaign(campaign_id, days))

    async def fund_campaign(
        self, campaign_id: str, amount_minor: int, *, idempotency_key: Optional[str] = None
    ) -> m.CampaignFunding:
        """Move money from the balance into a running campaign. Never repeated automatically; see :meth:`transfer`."""
        return await self._run(ep.fund_campaign(campaign_id, amount_minor, idempotency_key))

    async def set_campaign_link(self, campaign_id: str, link: str = "") -> str:
        """For a bot campaign: your own ``t.me/<the same bot>?start=…`` link; empty for the plain one."""
        return await self._run(ep.set_campaign_link(campaign_id, link))

    async def set_campaign_state(self, campaign_id: str, status: str) -> m.Status:
        """``active``, ``paused`` or ``closed`` (the rest of the budget returns to the balance). The answer may be
        ``closing``: the campaign waits up to 30 minutes for people who already started."""
        return await self._run(ep.set_campaign_state(campaign_id, status))

    async def catalog(self) -> List[m.CatalogItem]:
        """Working bots and chats with their audience, formats and minimum prices."""
        return await self._run(ep.catalog())

    async def set_catalog_cart(self, platform_ids: Iterable[str]) -> List[str]:
        """The next impressions created in the Boostly bot within a day go only to these bots and chats."""
        return await self._run(ep.set_catalog_cart(platform_ids))

    async def factory_key_status(self) -> m.FactoryKeyStatus:
        return await self._run(ep.factory_key_status())

    async def issue_factory_key(self) -> m.FactoryKey:
        """Issue (or reissue) the factory key; the previous one stops working. Shown once."""
        return await self._run(ep.issue_factory_key())

    async def revoke_factory_key(self) -> None:
        await self._run(ep.revoke_factory_key())
