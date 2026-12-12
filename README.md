<p align="center">
  <a href="https://www.boostlyofficial.online/"><img src="https://raw.githubusercontent.com/Boostly-Official/boostly-python/main/.github/assets/logo.png" alt="Boostly logo" width="96" height="96"></a>
</p>

<h1 align="center">Boostly — Telegram Advertising &amp; Monetization Platform</h1>

<p align="center"><b>Official Python SDK for the Boostly API</b><br>
Monetize Telegram bots and Mini Apps with tasks, verify completions and run campaigns — from Python.</p>

<p align="center">
  <a href="https://github.com/Boostly-Official/boostly-python/actions/workflows/ci.yml"><img src="https://github.com/Boostly-Official/boostly-python/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
  <a href="https://pypi.org/project/boostly-sdk/"><img src="https://img.shields.io/pypi/v/boostly-sdk.svg" alt="PyPI version"></a>
  <a href="https://pypi.org/project/boostly-sdk/"><img src="https://img.shields.io/pypi/pyversions/boostly-sdk.svg" alt="Python versions"></a>
  <a href="https://github.com/Boostly-Official/boostly-python/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://www.boostlyofficial.online/">Website</a> ·
  <a href="https://www.boostlyofficial.online/docs">API guide</a> ·
  <a href="https://www.boostlyofficial.online/docs/api">API reference</a> ·
  <a href="https://t.me/boostly_official_bot">@boostly_official_bot</a> ·
  <a href="https://t.me/boostly_news">@boostly_news</a> ·
  <a href="https://github.com/Boostly-Official/boostly-python/blob/main/README.ru.md">Русский</a>
</p>

---

**Boostly** is a Telegram advertising network. Advertisers pay for real subscribers, bot starts and impressions;
owners of Telegram bots and Mini Apps earn by showing them tasks. **Boostly Python SDK** is the typed client for the
[Boostly API](https://www.boostlyofficial.online/docs/api) — the Telegram advertising API behind Telegram bot
monetization and Telegram Mini App monetization on Boostly:

- **Platform API** (the key of your bot): tasks for a user, the «Check» button, mandatory subscription, events,
  webhooks, impressions, integration self-test.
- **Bot factory** (factory key): connect and manage many bots with one key.
- **Advertiser API** (personal key): balance, transfers, campaigns, the catalog of bots.

Sync and async clients with the same methods, typed models, one error hierarchy, retries that never repeat a money
operation, and a single dependency: [`httpx`](https://www.python-httpx.org/).

## Contents

[Installation](#installation) · [Quick start](#quick-start) · [API keys](#getting-an-api-key) ·
[Async](#async-aiogram-python-telegram-bot) · [Methods](#methods) · [Rewards](#giving-rewards) ·
[Mandatory subscription](#mandatory-subscription) · [Events and webhooks](#events-and-webhooks) · [Money](#money) ·
[Errors](#errors) · [Retries](#retries-and-money-safety) · [Configuration](#configuration) ·
[Advertiser API](#advertiser-api) · [Bot factory](#bot-factory) · [FAQ](#faq)

## Installation

```bash
pip install boostly-sdk
```

Python 3.10 – 3.14. The import name is `boostly`.

## Quick start

```python
from boostly import Boostly

with Boostly() as boostly:  # reads the platform key from BOOSTLY_API_KEY
    page = boostly.tasks(user_id, language_code="en")
    for task in page.tasks:
        print(task.title, task.url)  # a button: text task.title, link task.url exactly as given

    result = boostly.check(user_id, task_id)  # the «Check» button
    if result.rewardable:
        give_reward_once(user_id, result.id)  # one reward per task id
```

Complete programs are in [`examples/`](https://github.com/Boostly-Official/boostly-python/blob/main/examples/): [sync](https://github.com/Boostly-Official/boostly-python/blob/main/examples/quickstart_sync.py),
[async](https://github.com/Boostly-Official/boostly-python/blob/main/examples/quickstart_async.py), [aiogram](https://github.com/Boostly-Official/boostly-python/blob/main/examples/aiogram_bot.py),
[python-telegram-bot](https://github.com/Boostly-Official/boostly-python/blob/main/examples/ptb_bot.py), [webhook receiver](https://github.com/Boostly-Official/boostly-python/blob/main/examples/webhook_receiver.py),
[advertiser](https://github.com/Boostly-Official/boostly-python/blob/main/examples/advertiser.py). The test suite runs every example and the quick start above, and compiles
every code block of this README.

## Getting an API key

Open [@boostly_official_bot](https://t.me/boostly_official_bot):

| Key | Where to get it | Client | Environment variable |
|---|---|---|---|
| Platform key (one bot) | «Заработать» → «В ботах» → your bot → «Настройки» → «Подключение» → «API-ключ» | `Boostly`, `AsyncBoostly` | `BOOSTLY_API_KEY` |
| Factory key (`blf_…`) | «Кабинет» → «Для разработчика» → «Ключ фабрики», or `/factory_key` | `BoostlyFactory`, `AsyncBoostlyFactory` | `BOOSTLY_FACTORY_KEY` |
| Personal key (account) | `/api_key` | `BoostlyAdvertiser`, `AsyncBoostlyAdvertiser` | `BOOSTLY_ADVERTISER_KEY` |

`BOOSTLY_BASE_URL` overrides the API address (default `https://www.boostlyofficial.online`).

Keep keys on your server, in environment variables or a secret store — never in code, a Mini App or a public
repository. The personal key controls the whole account, money included.

## Async (aiogram, python-telegram-bot)

`AsyncBoostly` has exactly the same methods. Create **one** client for the whole bot and close it on shutdown:

```python
import boostly

client = boostly.AsyncBoostly()


async def on_tasks(message):
    user = message.from_user
    page = await client.tasks(user.id, language_code=user.language_code, is_premium=user.is_premium)
    ...


async def on_shutdown():
    await client.close()
```

Full bots: [aiogram 3](https://github.com/Boostly-Official/boostly-python/blob/main/examples/aiogram_bot.py) (tasks, «Check», mandatory subscription middleware) and
[python-telegram-bot](https://github.com/Boostly-Official/boostly-python/blob/main/examples/ptb_bot.py).

## Methods

Each method is one documented route of the [Boostly API](https://www.boostlyofficial.online/docs/api) — 45 routes
in total. «Retried» says whether the SDK may repeat the request by itself (see [Retries](#retries-and-money-safety)).

### Platform API — `Boostly` / `AsyncBoostly`

| Method | Route | Returns | Retried |
|---|---|---|---|
| `tasks(user_id, *, language_code, first_name, username, is_premium, gender, age, limit, kind, exclude, init_data)` | `GET /v1/tasks` | `TaskList` | yes |
| `check(user_id, task_id)` | `POST /v1/tasks/{id}/check` | `CheckResult` | no |
| `check_many(user_id, task_ids)` | `POST /v1/tasks/check` (30 ids per request) | `BatchCheckResult` | no |
| `gate(user_id, *, language_code, first_name, username, is_premium, fail_open=True)` | `GET /v1/gate` | `GateResult` | no — fails open |
| `gate_check(user_id)` | `POST /v1/gate/check` | `GateResult` | yes |
| `show_ad(user_id, *, language_code, is_premium)` | `POST /v1/ads/show` | `AdShowResult` | **no** |
| `events(after_sequence=0)`, `iter_events(after_sequence=0)` | `GET /v1/events` | `list[Event]`, iterator | yes |
| `set_webhook(url)` | `PUT /v1/webhook` | `WebhookConfig` | no |
| `webhook_status()` | `GET /v1/webhook` | `WebhookStatus` | yes |
| `delete_webhook()` | `DELETE /v1/webhook` | `WebhookConfig` | yes |
| `test_webhook()` | `POST /v1/webhook/test` | `WebhookTestResult` | no |
| `sandbox_run(send_webhook=False)` | `POST /v1/sandbox/run` | `dict` | no |
| `webhook_history()` | `GET /v1/webhook/history` | `list[dict]` | yes |
| `webhook_replay(sequence)` | `POST /v1/webhook/replay/{sequence}` | `dict` | no |
| `self_test()` | `GET /v1/self-test` | `SelfTest` | yes |
| `stats()` | `GET /v1/factory/child/stats` | `BotStats` | yes |

### Bot factory — `BoostlyFactory` / `AsyncBoostlyFactory`

| Method | Route | Returns | Retried |
|---|---|---|---|
| `bots(*, offset, limit, status, activity)`, `iter_bots(...)` | `GET /v1/factory/bots` | `FactoryBotPage`, iterator | yes |
| `connect(bot_token, *, consent, **settings)` | `POST /v1/factory/bots` | `ConnectResult` | **no** |
| `bot(bot_id)` | `GET /v1/factory/bots/{bot_id}` | `FactoryBot` | yes |
| `update(bot_id, *, is_active, **settings)` | `PATCH /v1/factory/bots/{bot_id}` | `FactoryBot` | yes |
| `bot_sources(bot_id)` | `GET /v1/factory/bots/{bot_id}/sources` | `list[BotSource]` | yes |
| `set_bot_source(bot_id, provider, enabled)` | `PATCH /v1/factory/bots/{bot_id}/sources/{provider}` | `list[BotSource]` | yes |
| `bot_stats(bot_id)` | `GET /v1/factory/bots/{bot_id}/stats` | `BotStats` | yes |
| `bot_self_test(bot_id)` | `GET /v1/factory/bots/{bot_id}/self-test` | `SelfTest` | yes |
| `rotate_key(bot_id)` | `POST /v1/factory/bots/{bot_id}/api-key` | `ApiKey` | **no** |

Settings: `max_tasks` (1–30), `refresh_seconds` (60–604800), `only_channels`, `op_enabled`, `op_tasks` (1–10),
`min_price`, `excluded_topics`, `excluded_offers`, `direct_task_links`, `smart_order`.

### Advertiser API — `BoostlyAdvertiser` / `AsyncBoostlyAdvertiser`

| Method | Route | Returns | Retried |
|---|---|---|---|
| `balance()` | `GET /balance` | `Balance` | yes |
| `history()` | `GET /history` | `list[HistoryEntry]` | yes |
| `transfer_recipient(recipient)` | `GET /balance/transfer-recipient` | `TransferRecipient` | yes |
| `transfer(recipient_telegram_id, amount_minor, *, idempotency_key)` | `POST /balance/transfers` | `Transfer` | **never** |
| `campaigns_meta()` | `GET /campaigns/meta` | `CampaignsMeta` | yes |
| `campaigns()` | `GET /campaigns` | `list[Campaign]` | yes |
| `campaign(campaign_id)` | `GET /campaigns/{id}` | `Campaign` | yes |
| `create_campaign(*, kind, price_minor, budget_minor, limit_total, ...)` | `POST /campaigns` | `CampaignCreated` | **never** |
| `edit_campaign(campaign_id, *, title, topic, price_minor, budget_minor, limit_total)` | `PATCH /campaigns/{id}` | `Status` | yes |
| `delete_campaign(campaign_id)` | `DELETE /campaigns/{id}` | `Status` | no |
| `set_campaign_bots(campaign_id, platform_ids)` | `POST /campaigns/{id}/bots` | `list[str]` | yes |
| `spread_campaign(campaign_id, days)` | `POST /campaigns/{id}/spread` | `int` (daily limit) | yes |
| `fund_campaign(campaign_id, amount_minor, *, idempotency_key)` | `POST /campaigns/{id}/fund` | `CampaignFunding` | **never** |
| `set_campaign_link(campaign_id, link="")` | `POST /campaigns/{id}/link` | `str` | yes |
| `set_campaign_state(campaign_id, status)` | `POST /campaigns/{id}/state` | `Status` | **no** |
| `catalog()` | `GET /catalog` | `list[CatalogItem]` | yes |
| `set_catalog_cart(platform_ids)` | `POST /catalog/cart` | `list[str]` | yes |
| `factory_key_status()`, `issue_factory_key()`, `revoke_factory_key()` | `GET`, `POST`, `DELETE /factory/key` | | yes, **no**, yes |

Helpers: `rewardable()`, `verify_webhook()`, `parse_webhook()`, `minor_to_usd()`, `usd_to_minor()`, `format_usd()`.

Every model keeps the full JSON answer in `.raw`; `model["field"]` and `model.get("field")` read it, so a field Boostly
adds later is available before the SDK knows it.

## Giving rewards

```python
result = boostly.check(user_id, task_id)
if result.rewardable:  # status "confirmed", paid, and not a mandatory-subscription task
    give_reward_once(user_id, result.id)
elif result.status == "verification_error":
    ...  # Telegram or a network did not answer: ask the user to press «Check» again later
elif result.refresh_tasks:
    ...  # the task is gone: remove its button and show a new list
```

- Reward **once per task id**: the button and the `task.confirmed` event can report the same task twice.
- Statuses: `confirmed`, `incomplete` (with `code="open_required"` the user did not open the task by its button),
  `pending`, `verification_error`, `rejected`, `unavailable`, `reverted`, `not_counted`.
- Keep a reward frozen for 3 days or until `release_at`; take it back on `rejected`, `not_counted` or
  `task.reverted`. Details: [API guide](https://www.boostlyofficial.online/docs), section «Награда пользователю».

## Mandatory subscription

```python
gate = boostly.gate(user.id, language_code=user.language_code)
if not gate.access:
    show(gate.text, buttons=[(t.title, t.url) for t in gate.tasks] + [("Check", "gate-check")])
else:
    answer_normally()
```

On any error of Boostly — network, timeout, limit, server error, a refused key or an unexpected answer — `gate()` lets
the user through (`access=True, fail_open=True`), as the API asks, and is never retried: your bot never waits longer
than one timeout. Errors that will not pass by themselves (such as a revoked key) are logged as warnings on the
`boostly` logger. Pass `fail_open=False` to get the error instead. The «Check» button calls `boostly.gate_check(user_id)`.

## Events and webhooks

Poll the event feed every 15–60 seconds, or receive the same events by webhook:

```python
last = load_last_sequence()
for event in boostly.iter_events(after_sequence=last):
    if boostly.rewardable(event):  # "task.confirmed", paid, not a mandatory-subscription task
        give_reward_once(event.payload["telegram_user"], event.task_id)
    save_last_sequence(event.sequence)  # events can repeat: deduplicate by event.id
```

```python
config = boostly.set_webhook("https://your-bot.example/boostly")
store_secret(config.webhook_secret)  # shown once; a new one on every call

# in your web handler, with the RAW request body:
event = boostly.parse_webhook(raw_body, request.headers, webhook_secret)  # raises WebhookSignatureError
```

`verify_webhook(body, headers, secret)` checks `X-Boostly-Signature` (HMAC-SHA256 of `timestamp.body`) in constant
time and refuses requests older than 5 minutes. A receiver: [`examples/webhook_receiver.py`](https://github.com/Boostly-Official/boostly-python/blob/main/examples/webhook_receiver.py).

## Money

Amounts are integers in **minor units: 1 unit = 1/10000 USD** (`price_unit` in answers). Never use `float`:

```python
from boostly import format_usd, minor_to_usd, usd_to_minor

usd_to_minor("5.50")  # 55000
minor_to_usd(12345)  # Decimal('1.2345')
format_usd(500)  # '$0.05'
```

`usd_to_minor(0.1)` raises `TypeError`: floats are refused on purpose. Amount arguments of money methods must be
`int` minor units from 1 to 10¹².

## Errors

Every error is a `boostly.BoostlyError` with `code`, `status`, `retryable`, `retry_after`, `method`, `path` and, for
money operations, `idempotency_key`. Messages never contain keys, headers or request bodies.

| Exception | When | `retryable` |
|---|---|---|
| `BoostlyConnectionError` | no internet, DNS (`dns_error`), TLS (`tls_error`), connection refused or reset | yes (an unverifiable certificate: no) |
| `BoostlyTimeoutError` | connect, read, write or pool timeout | yes |
| `BadRequestError` | HTTP 400 | no |
| `AuthenticationError` | HTTP 401: missing, wrong or revoked key, or a blocked account | no |
| `PermissionDeniedError` | HTTP 403 | no |
| `NotFoundError` | HTTP 404: no such task, campaign or bot for this key | no |
| `ConflictError` | HTTP 409: the current state forbids it (`code` says why: `task_expired`, `webhook_not_set`…) | no |
| `InsufficientFundsError` | HTTP 409 `insufficient_funds` | no |
| `IdempotencyConflictError` | HTTP 409 `idempotency_conflict`: the key was used for a different request | no |
| `ValidationError` | HTTP 422; `fields` names the rejected fields | no |
| `RateLimitError` | HTTP 429 (`rate_limited`, `busy`); wait `retry_after` seconds | yes |
| `ServerError` | HTTP 5xx, including proxy pages such as 502 or 522 | yes |
| `UnexpectedResponseError` | not JSON, empty, or a structure this SDK version does not understand | no |
| `UnexpectedRedirectError` | a 3xx answer: redirects are never followed | no |
| `WebhookSignatureError` | a webhook whose signature, timestamp or body does not verify | no |

Invalid arguments (`limit=0`, a float amount, an unknown `kind`) raise `ValueError` / `TypeError` before any request.

```python
import boostly

try:
    result = client.check(user_id, task_id)
except boostly.RateLimitError as error:
    reply(f"Too many checks, try again in {int(error.retry_after or 5)} s")
except boostly.AuthenticationError:
    alert_admin("The Boostly key is wrong or revoked")
except boostly.BoostlyConnectionError:
    reply("Boostly is not reachable, try again in a minute")
except boostly.BoostlyError as error:
    log.warning("Boostly refused: %s", error.code)
```

## Retries and money safety

`check()` and `check_many()` are not retried automatically. Their SDK-managed default read timeout is 15 seconds; explicitly configured timeouts and custom HTTP clients retain their settings.

By default the SDK makes up to 3 attempts with exponential backoff and jitter (0.5 s, 1 s, … at most 8 s) and honours
`Retry-After` up to 30 seconds; a longer wait is passed to you as `RateLimitError.retry_after`. It repeats only:

- requests that cannot change anything twice — reads, gate checks, settings updates (the «Retried» column).

Nothing else is repeated automatically, whatever the error — not even when the connection could not be opened.
`BoostlyConnectionError.sent` is `False` in that case: the request surely did not reach Boostly.

**Transfers, campaign funding and creation, ad shows, closing a campaign, connecting a bot and key rotation are never
repeated automatically.** `transfer()`, `fund_campaign()` and `create_campaign()` always send an `Idempotency-Key`.
After a network error repeat the call yourself with the same key — Boostly returns the first result instead of moving
money or creating a campaign twice:

```python
try:
    done = advertiser.transfer(recipient_id, amount_minor)
except boostly.BoostlyConnectionError as error:
    done = advertiser.transfer(recipient_id, amount_minor, idempotency_key=error.idempotency_key)
```

```python
from boostly import Boostly, RetryPolicy

patient = Boostly(retry=RetryPolicy(max_attempts=5, backoff=1.0, max_backoff=10.0))
strict = Boostly(retry=False)  # no retries at all
```

## Configuration

```python
import httpx
from boostly import AsyncBoostly

client = AsyncBoostly(
    "PLATFORM_KEY",  # or BOOSTLY_API_KEY
    base_url="https://www.boostlyofficial.online",  # https only (http only for localhost)
    timeout=10.0,  # seconds, or httpx.Timeout(10, connect=5)
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    user_agent="my-bot/1.0",  # appended to the SDK's User-Agent
)
```

- One client reuses its connections: create it once and share it (safe across threads and asyncio tasks).
- `http_client=` takes your own `httpx.Client` / `httpx.AsyncClient` (proxy, custom CA); the SDK does not close it.
- The client the SDK creates always verifies TLS certificates and never follows redirects, so the key is never sent
  to another host.
- Logging: `logging.getLogger("boostly")` writes one DEBUG line per request (method, path, outcome, time) — no keys,
  bodies or user ids.
- Answers larger than 8 MiB are refused (`response_too_large`).

## Advertiser API

```python
from boostly import BoostlyAdvertiser, format_usd

with BoostlyAdvertiser() as advertiser:  # BOOSTLY_ADVERTISER_KEY
    print(format_usd(advertiser.balance().available_minor))
    meta = advertiser.campaigns_meta()
    made = advertiser.create_campaign(
        kind="channel",
        channel_ref="@my_channel",
        price_minor=meta.price_tiers[0].price_minor,
        budget_minor=100_000,
        limit_total=1000,
    )
    print(made.id, made.status)  # "pending": moderation; the budget is reserved on approval
```

Campaign kinds: `channel` (`channel_ref` or `channel_id`; the Boostly bot must be an admin there), `bot`
(`bot_token`, optional `bot_link`), `link` (`link`), `folder` (`link` to `t.me/addlist/…` and `channel_ref` of one
channel of the folder).

## Bot factory

```python
from boostly import BoostlyFactory

with BoostlyFactory() as factory:  # BOOSTLY_FACTORY_KEY
    result = factory.connect(bot_token, consent=True, max_tasks=5)
    if result.created:
        save_platform_key(result.bot.bot_id, result.api_key)  # shown once
    for bot in factory.iter_bots(status="active"):
        print(bot.username, factory.bot_stats(bot.bot_id).earned_minor)
```

`consent=True` confirms that the bot owner accepts the Boostly terms for this bot.

## FAQ

**Which Python versions are supported?** 3.10, 3.11, 3.12, 3.13 and 3.14.

**Sync or async?** Async (`AsyncBoostly`) for aiogram, python-telegram-bot and other asyncio code; sync (`Boostly`)
for scripts, threads, Django or Flask. Both send exactly the same requests.

**Can a retry charge me twice?** No. Money operations are never repeated by the SDK, and a repeat you make with the
same `idempotency_key` returns the first result.

**What if Boostly is down or answers with an error during the mandatory subscription check?** `gate()` lets the user in (`fail_open=True`).

**Where is a field the SDK does not know yet?** In `model.raw` (or `model["field"]`).

**I used the earlier single-file client from the website (`/sdk/boostly.py`).** Method names are the same; answers
are now typed models (`page.tasks`, `result.status`), and `page["tasks"]` still works. `BoostlyFactory` no longer
inherits the platform methods, and `connect()` needs `consent=True`. See the [CHANGELOG](https://github.com/Boostly-Official/boostly-python/blob/main/CHANGELOG.md).

**Is there a sandbox?** No separate sandbox is documented. Do not try money operations on production with real funds.

## Security

Report vulnerabilities privately — see [SECURITY.md](https://github.com/Boostly-Official/boostly-python/blob/main/SECURITY.md). Never put an API key into a public repository, an
issue, a Mini App or other client-side code.

## Contributing

See [CONTRIBUTING.md](https://github.com/Boostly-Official/boostly-python/blob/main/CONTRIBUTING.md). The SDK follows the public API exactly and never adds methods the Boostly API
does not have.

## License

The SDK is released under the [MIT License](https://github.com/Boostly-Official/boostly-python/blob/main/LICENSE). The license covers this SDK only, not the Boostly service.

<p align="center">
  <a href="https://www.boostlyofficial.online/">boostlyofficial.online</a> ·
  <a href="https://t.me/boostly_official_bot">Boostly bot</a> ·
  <a href="https://t.me/boostly_news">Boostly news</a>
</p>
