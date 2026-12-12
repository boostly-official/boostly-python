# Changelog

All notable changes to `boostly-sdk` are listed here. The project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.1]

- Task checks no longer retry automatically; their SDK-managed default read timeout is 15 seconds. Caller-supplied timeouts remain unchanged.
- Exclusions preserve complete task IDs within the 50-ID and 2000-character limits.
- Added sandbox runs, manual webhook history and replay, and typed campaign price grids, audiences and protection.
- Improved aiogram example lifecycle, onboarding, verification statuses and sponsor refresh.

## [1.0.1]

### Fixed

- `usd_to_minor()`, `minor_to_usd()` and `format_usd()` no longer depend on the caller's decimal context: with a
  lowered `decimal` precision `usd_to_minor("123.4567")` returned `1234570` instead of `1234567`. They now use
  exact integer arithmetic. An absurdly large amount (more than 40 digits of minor units) raises `ValueError`.
- `examples/aiogram_bot.py` follows two documented answers of the mandatory subscription: nothing is sent when Flyer
  has already sent its channels (`sent_by="flyer"` with no tasks), and `code="gate_first"` asks for the list again
  and shows it.

### Tests

- Every SDK method is checked against the exact HTTP method and path it calls (42 operations), not only by count.

## [1.0.0] — first PyPI release

The first release of the official Boostly Python SDK on PyPI, published as `boostly-sdk` (module `boostly`).

### Added

- Clients for all three parts of the public Boostly API, each as a sync and an async class with the same methods:
  - platform API: `Boostly` / `AsyncBoostly` (13 routes);
  - bot factory: `BoostlyFactory` / `AsyncBoostlyFactory` (9 routes);
  - advertiser API: `BoostlyAdvertiser` / `AsyncBoostlyAdvertiser` (20 routes, including the personal factory-key routes).
- Typed, frozen models for every answer. Each model keeps the full JSON in `.raw`, and `model["field"]` still works.
- One error hierarchy: `BoostlyError` → connection, timeout, API (400/401/403/404/409/422/429/5xx), unexpected
  response, redirect and webhook-signature errors. Every error carries `code`, `status`, `retryable` and `retry_after`.
- Bounded retries with exponential backoff, jitter and `Retry-After`, only for calls that are safe to repeat.
- Money operations (`transfer`, `fund_campaign`, `create_campaign`) always send an `Idempotency-Key` and are never
  repeated by the SDK. The key is on the error, so you can repeat the call yourself safely.
- `gate()` lets the user through on any error of Boostly (`fail_open=True`), as the API asks; errors that will not
  pass by themselves are logged as warnings.
- `edit_campaign()` changes the title, topic, price, budget and limit of a campaign on moderation.
- Webhook helpers: `verify_webhook`, `parse_webhook`, `rewardable`.
- Money helpers: `usd_to_minor`, `minor_to_usd`, `format_usd` (exact `Decimal`, no `float`).
- Keys and the base URL from environment variables: `BOOSTLY_API_KEY`, `BOOSTLY_FACTORY_KEY`,
  `BOOSTLY_ADVERTISER_KEY`, `BOOSTLY_BASE_URL`.
- Examples for plain Python, asyncio, aiogram 3, python-telegram-bot, a FastAPI webhook receiver and an advertiser
  script.
- `py.typed`: type information for mypy and pyright.

### Security

- TLS certificates are always verified. Redirects are never followed, so the key is never sent to another host.
- `https` is required for the base URL (`http` is allowed only for `localhost`).
- Keys never appear in `repr()`, error messages or logs.
- Secrets that the server echoes back (the key, a bot token, a webhook secret, Telegram `initData`) are replaced by
  `[redacted]` in `error.code`, `error.body`, validation fields and redirect targets. The httpx exception, which keeps
  the request with its `Authorization` header, is not kept in the exception chain.
- A call that changes state is never repeated automatically, even when the connection could not be opened.
- Answers larger than 8 MiB are refused.

### Migrating from the single-file client on the Boostly site

Before this release the SDK was downloaded from the Boostly site (`/sdk/boostly.py` or `boostly-python.tar.gz`,
distribution name `boostly`). That distribution installs the same `boostly` module. Remove it before installing this
one:

```bash
pip uninstall boostly
pip install boostly-sdk
```

What changed:

- Answers are typed models instead of dicts. Attribute access is new (`page.tasks`, `result.status`); `page["tasks"]`
  and `result.get("status")` still work.
- `rewardable()` and `verify_webhook()` work as before; `rewardable()` also takes `CheckResult` and `Event` models.
- The key can come from an environment variable, so `api_key` is optional.
- The `client=` argument is now `http_client=`.
- `BoostlyFactory` no longer inherits the platform methods (`tasks`, `check`…). Use `Boostly` with a bot's platform
  key for those.
- `BoostlyFactory.connect()` requires `consent=True`. The old client sent the consent silently; the SDK now asks you
  to confirm that the bot owner accepts the Boostly terms.
- `BoostlyError` keeps `code`, `status`, `retryable` and `retry_after`. Specific subclasses such as `RateLimitError`
  and `AuthenticationError` are new.
- New: the advertiser API (`BoostlyAdvertiser`), retries and `iter_bots()`.

[Unreleased]: https://github.com/Boostly-Official/boostly-python/compare/v1.1.1...HEAD
[1.1.1]: https://github.com/Boostly-Official/boostly-python/compare/v1.0.1...v1.1.1
[1.0.1]: https://github.com/Boostly-Official/boostly-python/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/Boostly-Official/boostly-python/releases/tag/v1.0.0
