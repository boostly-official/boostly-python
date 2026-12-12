"""Synchronous clients (threads, scripts, python-telegram-bot in sync mode, Django, Flask)."""

from __future__ import annotations

import time
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, TypeVar, Union

import httpx

from . import _endpoints as ep
from . import _transport as t
from . import models as m
from ._base import _Core
from .errors import BoostlyError
from .webhooks import parse_webhook, rewardable, verify_webhook

T = TypeVar("T")


class _SyncClient(_Core):
    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: t.TimeoutTypes = None,
        retry: Union[t.RetryPolicy, int, bool, None] = None,
        http_client: Optional[httpx.Client] = None,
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
        if http_client is not None and not isinstance(http_client, httpx.Client):
            raise TypeError("http_client must be an httpx.Client (use the Async… client for httpx.AsyncClient)")
        # TLS certificates are always verified by the client the SDK creates; redirects are never followed.
        self._http = http_client or httpx.Client(
            timeout=self._timeout, limits=limits or t.DEFAULT_LIMITS, follow_redirects=False
        )
        self._own = http_client is None
        self._closed = False

    # ── lifecycle ──

    def close(self) -> None:
        """Close the connections (only those of a client the SDK created itself). Safe to call twice."""
        if self._own and not self._closed:
            self._http.close()
        self._closed = True

    def __enter__(self: T) -> T:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ── execution ──

    def _once(self, call: t.Call[T]) -> T:
        try:
            return self._attempt(call)
        except BoostlyError as error:
            failure = t.detach(error, t.call_secrets(self._key, call))
        raise failure  # outside the except block: the httpx exception does not become its __context__

    def _attempt(self, call: t.Call[T]) -> T:
        if self._closed:
            raise RuntimeError("this Boostly client is closed")
        request = self._build(self._http, call)
        try:
            response = self._http.send(request, stream=True, follow_redirects=False)
        except httpx.TransportError as error:
            raise t.transport_error(error, call) from error
        try:
            if response.is_redirect or 300 <= response.status_code < 400:
                raise t.redirect_error(response, call, t.call_secrets(self._key, call))
            if self._content_length(response) > t.MAX_RESPONSE_BYTES:
                raise t.too_large(call)
            chunks, size = [], 0
            try:
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > t.MAX_RESPONSE_BYTES:
                        raise t.too_large(call)
                    chunks.append(chunk)
            except httpx.TransportError as error:
                raise t.transport_error(error, call) from error
            status, headers = response.status_code, response.headers
        finally:
            response.close()
        return t.decode(status, b"".join(chunks), headers, call, t.call_secrets(self._key, call))  # type: ignore[no-any-return]

    def _run(self, call: t.Call[T], retry: Optional[t.RetryPolicy] = None) -> T:
        policy = retry or self.retry
        attempt = 0
        while True:
            attempt += 1
            started = time.monotonic()
            try:
                result = self._once(call)
            except BoostlyError as error:
                wait = t.should_retry(error, call, attempt, policy)
                t.log_result(
                    call, attempt, started, f"{error.code}" + (f", retry in {wait:.1f}s" if wait is not None else "")
                )
                if wait is None:
                    raise
                time.sleep(wait)
                continue
            t.log_result(call, attempt, started, "ok")
            return result


class Boostly(_SyncClient):
    """Platform API of one bot: tasks, checks, mandatory subscription, events, webhooks, impressions.

    The key is the bot's platform key from the Boostly bot (or ``BOOSTLY_API_KEY``)::

        with Boostly() as boostly:
            page = boostly.tasks(user.id, language_code=user.language_code)
    """

    rewardable = staticmethod(rewardable)
    verify_webhook = staticmethod(verify_webhook)
    parse_webhook = staticmethod(parse_webhook)

    def tasks(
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
        return self._run(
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

    def check(self, user_id: int, task_id: str) -> m.CheckResult:
        """The «Check» button of one task. Reward only when ``result.rewardable``, once per task id."""
        return self._run(ep.check(user_id, task_id))

    def check_many(self, user_id: int, task_ids: Iterable[str]) -> m.BatchCheckResult:
        """Check any number of tasks of one user (sent 30 at a time). ``confirmed_ids`` may be rewarded."""
        chunks = ep.task_chunks(task_ids)
        if not chunks:
            return m.BatchCheckResult.merge([])
        return m.BatchCheckResult.merge([self._run(ep.check_batch(user_id, part)) for part in chunks])

    def gate(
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
            return self._run(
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

    def gate_check(self, user_id: int) -> m.GateResult:
        """The «Check» button of the mandatory subscription."""
        return self._run(ep.gate_check(user_id))

    def show_ad(
        self, user_id: int, *, language_code: Optional[str] = None, is_premium: Optional[bool] = None
    ) -> m.AdShowResult:
        """Impressions: ask Boostly to send an ad after your bot answered. Never repeated automatically."""
        return self._run(ep.show_ad(user_id, language_code=language_code, is_premium=is_premium))

    def events(self, after_sequence: int = 0) -> List[m.Event]:
        """Up to 100 events after ``after_sequence``. Store the last processed sequence; deduplicate by id."""
        return self._run(ep.events(after_sequence))

    def iter_events(self, after_sequence: int = 0) -> Iterator[m.Event]:
        """All events after ``after_sequence``, page by page, until none are left."""
        while True:
            page = self.events(after_sequence)
            if not page:
                return
            yield from page
            if page[-1].sequence <= after_sequence:
                return  # a server that does not move forward must not make this loop forever
            after_sequence = page[-1].sequence

    def set_webhook(self, url: str) -> m.WebhookConfig:
        """Send events to your HTTPS address. Store the returned ``webhook_secret`` (new on every call)."""
        return self._run(ep.set_webhook(url))

    def webhook_status(self) -> m.WebhookStatus:
        return self._run(ep.webhook_status())

    def delete_webhook(self) -> m.WebhookConfig:
        return self._run(ep.delete_webhook())

    def test_webhook(self) -> m.WebhookTestResult:
        """Send a ``webhook.test`` event to the address and report whether it answered 2xx."""
        return self._run(ep.test_webhook())

    def sandbox_run(self, *, send_webhook: bool = False) -> Dict[str, Any]:
        """Run test fixtures without real task credit; optionally send a test webhook."""
        return self._run(ep.sandbox_run(send_webhook))

    def webhook_history(self) -> List[Dict[str, Any]]:
        """Recent manual webhook deliveries."""
        return self._run(ep.webhook_history())

    def webhook_replay(self, sequence: int) -> Dict[str, Any]:
        """Replay a recorded event with its original ID, without automatic retries."""
        return self._run(ep.webhook_replay(sequence))

    def self_test(self) -> m.SelfTest:
        """How ready the integration is, in percent, and what to fix."""
        return self._run(ep.self_test())

    def stats(self) -> m.BotStats:
        """Earnings, holds and completed tasks of this bot (a Telegram bot platform)."""
        return self._run(ep.child_stats())


class BoostlyFactory(_SyncClient):
    """Bot factory: connect and manage many bots with one factory key (``blf_…``, or ``BOOSTLY_FACTORY_KEY``)."""

    _key_env = "BOOSTLY_FACTORY_KEY"
    _key_name = "factory_key"

    def bots(
        self, *, offset: int = 0, limit: int = 20, status: Optional[str] = None, activity: Optional[str] = None
    ) -> m.FactoryBotPage:
        """One page of your bots. ``status``: pending, active, disabled, rejected; ``activity``: online, idle,
        no_requests."""
        return self._run(ep.factory_bots(offset, limit, status, activity))

    def iter_bots(
        self, *, status: Optional[str] = None, activity: Optional[str] = None, page_size: int = 100
    ) -> Iterator[m.FactoryBot]:
        """All your bots, page by page."""
        offset = 0
        while True:
            page = self.bots(offset=offset, limit=page_size, status=status, activity=activity)
            yield from page.bots
            offset += len(page.bots)
            if not page.bots or offset >= page.total:
                return

    def connect(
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
        return self._run(ep.factory_connect(bot_token, consent, settings))

    def bot(self, bot_id: int) -> m.FactoryBot:
        """One bot by its Telegram ID."""
        return self._run(ep.factory_bot(bot_id))

    def update(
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
        return self._run(ep.factory_update(bot_id, is_active, settings))

    def bot_sources(self, bot_id: int) -> List[m.BotSource]:
        """Task networks of one bot and their state."""
        return self._run(ep.factory_sources(bot_id))

    def set_bot_source(self, bot_id: int, provider: str, enabled: bool) -> List[m.BotSource]:
        """Stop or resume one network's new tasks on a bot; tasks already given can still be checked."""
        return self._run(ep.factory_set_source(bot_id, provider, enabled))

    def bot_stats(self, bot_id: int) -> m.BotStats:
        return self._run(ep.factory_stats(bot_id))

    def bot_self_test(self, bot_id: int) -> m.SelfTest:
        return self._run(ep.factory_self_test(bot_id))

    def rotate_key(self, bot_id: int) -> m.ApiKey:
        """A new platform key for one bot; the old one stops working at once. Not repeated automatically."""
        return self._run(ep.factory_rotate_key(bot_id))


class BoostlyAdvertiser(_SyncClient):
    """Advertiser API: balance, campaigns, catalog. The key is your personal API key (``/api_key`` in the Boostly
    bot, or ``BOOSTLY_ADVERTISER_KEY``). It controls your whole account, money included: keep it on a server."""

    _key_env = "BOOSTLY_ADVERTISER_KEY"
    _key_name = "api_key"

    def balance(self) -> m.Balance:
        return self._run(ep.balance())

    def history(self) -> List[m.HistoryEntry]:
        """Deposits, campaign spending, earnings and withdrawals."""
        return self._run(ep.history())

    def transfer_recipient(self, recipient: Union[str, int]) -> m.TransferRecipient:
        """Look up a transfer recipient by Telegram ID or @username before sending money."""
        return self._run(ep.transfer_recipient(recipient))

    def transfer(
        self, recipient_telegram_id: int, amount_minor: int, *, idempotency_key: Optional[str] = None
    ) -> m.Transfer:
        """Send money from the available balance to another Boostly user.

        Never repeated automatically. An ``Idempotency-Key`` is always sent (generated if you pass none); on a
        network error repeat the call with ``idempotency_key=error.idempotency_key``: Boostly then returns the
        first result instead of sending the money twice.
        """
        return self._run(ep.transfer(recipient_telegram_id, amount_minor, idempotency_key))

    def campaigns_meta(self) -> m.CampaignsMeta:
        """Campaign kinds, price tiers, audiences and limits. Ask before creating a campaign."""
        return self._run(ep.campaigns_meta())

    def campaigns(self) -> List[m.Campaign]:
        """All campaigns of the account, newest first."""
        return self._run(ep.campaigns())

    def campaign(self, campaign_id: str) -> m.Campaign:
        """One campaign with today's count and the last 7 days."""
        return self._run(ep.campaign(campaign_id))

    def create_campaign(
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
        return self._run(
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

    def edit_campaign(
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
        return self._run(ep.edit_campaign(campaign_id, title, topic, price_minor, budget_minor, limit_total))

    def delete_campaign(self, campaign_id: str) -> m.Status:
        """Delete a campaign on moderation or rejected (no money moves)."""
        return self._run(ep.delete_campaign(campaign_id))

    def set_campaign_bots(self, campaign_id: str, platform_ids: Iterable[str]) -> List[str]:
        """Show the campaign only in these catalog bots and chats; an empty list means everywhere."""
        return self._run(ep.set_campaign_bots(campaign_id, platform_ids))

    def spread_campaign(self, campaign_id: str, days: int) -> int:
        """Set the daily limit so the rest is bought over ``days`` days. Returns the daily limit."""
        return self._run(ep.spread_campaign(campaign_id, days))

    def fund_campaign(
        self, campaign_id: str, amount_minor: int, *, idempotency_key: Optional[str] = None
    ) -> m.CampaignFunding:
        """Move money from the balance into a running campaign. Never repeated automatically; see :meth:`transfer`."""
        return self._run(ep.fund_campaign(campaign_id, amount_minor, idempotency_key))

    def set_campaign_link(self, campaign_id: str, link: str = "") -> str:
        """For a bot campaign: your own ``t.me/<the same bot>?start=…`` link; empty for the plain one."""
        return self._run(ep.set_campaign_link(campaign_id, link))

    def set_campaign_state(self, campaign_id: str, status: str) -> m.Status:
        """``active``, ``paused`` or ``closed`` (the rest of the budget returns to the balance). The answer may be
        ``closing``: the campaign waits up to 30 minutes for people who already started."""
        return self._run(ep.set_campaign_state(campaign_id, status))

    def catalog(self) -> List[m.CatalogItem]:
        """Working bots and chats with their audience, formats and minimum prices."""
        return self._run(ep.catalog())

    def set_catalog_cart(self, platform_ids: Iterable[str]) -> List[str]:
        """The next impressions created in the Boostly bot within a day go only to these bots and chats."""
        return self._run(ep.set_catalog_cart(platform_ids))

    def factory_key_status(self) -> m.FactoryKeyStatus:
        return self._run(ep.factory_key_status())

    def issue_factory_key(self) -> m.FactoryKey:
        """Issue (or reissue) the factory key; the previous one stops working. Shown once."""
        return self._run(ep.issue_factory_key())

    def revoke_factory_key(self) -> None:
        self._run(ep.revoke_factory_key())
