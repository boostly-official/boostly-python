<p align="center">
  <a href="https://www.boostlyofficial.online/"><img src="https://raw.githubusercontent.com/Boostly-Official/boostly-python/main/.github/assets/logo.png" alt="Логотип Boostly" width="96" height="96"></a>
</p>

<h1 align="center">Boostly — Telegram Advertising &amp; Monetization Platform</h1>

<p align="center"><b>Официальный Python SDK для API Boostly</b><br>
Монетизация Telegram-ботов и Mini Apps заданиями, проверка выполнений и рекламные кампании — из Python.</p>

<p align="center">
  <a href="https://github.com/Boostly-Official/boostly-python/actions/workflows/ci.yml"><img src="https://github.com/Boostly-Official/boostly-python/actions/workflows/ci.yml/badge.svg" alt="Тесты"></a>
  <a href="https://pypi.org/project/boostly-sdk/"><img src="https://img.shields.io/pypi/v/boostly-sdk.svg" alt="Версия на PyPI"></a>
  <a href="https://pypi.org/project/boostly-sdk/"><img src="https://img.shields.io/pypi/pyversions/boostly-sdk.svg" alt="Версии Python"></a>
  <a href="https://github.com/Boostly-Official/boostly-python/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="Лицензия MIT"></a>
</p>

<p align="center">
  <a href="https://www.boostlyofficial.online/">Сайт</a> ·
  <a href="https://www.boostlyofficial.online/docs">Инструкция по API</a> ·
  <a href="https://www.boostlyofficial.online/docs/api">Справочник API</a> ·
  <a href="https://t.me/boostly_official_bot">@boostly_official_bot</a> ·
  <a href="https://t.me/boostly_news">@boostly_news</a> ·
  <a href="https://github.com/Boostly-Official/boostly-python/blob/main/README.md">English</a>
</p>

---

**Boostly** — рекламная сеть в Telegram. Рекламодатели платят за реальных подписчиков, запуски ботов и показы;
владельцы Telegram-ботов и Mini Apps зарабатывают, показывая задания. **Boostly Python SDK** — типизированный клиент
[API Boostly](https://www.boostlyofficial.online/docs/api): рекламного API Telegram, на котором работает монетизация
Telegram-ботов и Telegram Mini Apps в Boostly.

- **API площадки** (ключ вашего бота): задания пользователю, кнопка «Проверить», обязательная подписка (ОП), события,
  вебхуки, показы, проверка подключения.
- **Фабрика ботов** (ключ фабрики): подключение и управление многими ботами одним ключом.
- **API рекламодателя** (личный ключ): баланс, переводы, кампании, каталог ботов.

Синхронный и асинхронный клиенты с одинаковыми методами, типизированные модели, единая иерархия ошибок, повторы,
которые никогда не повторяют денежную операцию, и одна зависимость — [`httpx`](https://www.python-httpx.org/).

## Содержание

[Установка](#установка) · [Быстрый старт](#быстрый-старт) · [Ключи API](#как-получить-ключ-api) ·
[Async](#async-aiogram-python-telegram-bot) · [Методы](#методы) · [Награда](#награда-пользователю) ·
[ОП](#обязательная-подписка) · [События и вебхуки](#события-и-вебхуки) · [Деньги](#деньги) · [Ошибки](#ошибки) ·
[Повторы](#повторы-и-безопасность-денег) · [Настройки](#настройки) · [Рекламодатель](#api-рекламодателя) ·
[Фабрика](#фабрика-ботов) · [Вопросы](#частые-вопросы)

## Установка

```bash
pip install boostly-sdk
```

Python 3.10 – 3.14. Модуль импортируется как `boostly`.

## Быстрый старт

```python
from boostly import Boostly

with Boostly() as boostly:  # ключ площадки берётся из BOOSTLY_API_KEY
    page = boostly.tasks(user_id, language_code="ru")
    for task in page.tasks:
        print(task.title, task.url)  # кнопка: текст task.title, ссылка task.url — ровно как пришла

    result = boostly.check(user_id, task_id)  # кнопка «Проверить»
    if result.rewardable:
        give_reward_once(user_id, result.id)  # одна награда на id задания
```

Готовые программы — в [`examples/`](https://github.com/Boostly-Official/boostly-python/blob/main/examples/): [sync](https://github.com/Boostly-Official/boostly-python/blob/main/examples/quickstart_sync.py),
[async](https://github.com/Boostly-Official/boostly-python/blob/main/examples/quickstart_async.py), [aiogram](https://github.com/Boostly-Official/boostly-python/blob/main/examples/aiogram_bot.py),
[python-telegram-bot](https://github.com/Boostly-Official/boostly-python/blob/main/examples/ptb_bot.py), [приём вебхуков](https://github.com/Boostly-Official/boostly-python/blob/main/examples/webhook_receiver.py),
[рекламодатель](https://github.com/Boostly-Official/boostly-python/blob/main/examples/advertiser.py). Тесты запускают каждый пример и быстрый старт и компилируют каждый блок кода
этого README.

## Как получить ключ API

Откройте [@boostly_official_bot](https://t.me/boostly_official_bot):

| Ключ | Где взять | Клиент | Переменная окружения |
|---|---|---|---|
| Ключ площадки (один бот) | «Заработать» → «В ботах» → ваш бот → «Настройки» → «Подключение» → «API-ключ» | `Boostly`, `AsyncBoostly` | `BOOSTLY_API_KEY` |
| Ключ фабрики (`blf_…`) | «Кабинет» → «Для разработчика» → «Ключ фабрики» или `/factory_key` | `BoostlyFactory`, `AsyncBoostlyFactory` | `BOOSTLY_FACTORY_KEY` |
| Личный ключ (аккаунт) | `/api_key` | `BoostlyAdvertiser`, `AsyncBoostlyAdvertiser` | `BOOSTLY_ADVERTISER_KEY` |

`BOOSTLY_BASE_URL` меняет адрес API (по умолчанию `https://www.boostlyofficial.online`).

Храните ключи на сервере — в переменных окружения или хранилище секретов. Не вставляйте их в код, Mini App или
публичный репозиторий. Личный ключ управляет всем аккаунтом, включая деньги.

## Async (aiogram, python-telegram-bot)

У `AsyncBoostly` те же методы. Создайте **один** клиент на весь бот и закройте его при остановке:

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

Полные боты: [aiogram 3](https://github.com/Boostly-Official/boostly-python/blob/main/examples/aiogram_bot.py) (задания, «Проверить», middleware обязательной подписки) и
[python-telegram-bot](https://github.com/Boostly-Official/boostly-python/blob/main/examples/ptb_bot.py).

## Методы

Каждый метод — один документированный маршрут [API Boostly](https://www.boostlyofficial.online/docs/api), всего 45.
«Повтор» — может ли SDK сам повторить запрос (см. [Повторы](#повторы-и-безопасность-денег)).

### API площадки — `Boostly` / `AsyncBoostly`

| Метод | Маршрут | Возвращает | Повтор |
|---|---|---|---|
| `tasks(user_id, *, language_code, first_name, username, is_premium, gender, age, limit, kind, exclude, init_data)` | `GET /v1/tasks` | `TaskList` | да |
| `check(user_id, task_id)` | `POST /v1/tasks/{id}/check` | `CheckResult` | нет |
| `check_many(user_id, task_ids)` | `POST /v1/tasks/check` (по 30 id) | `BatchCheckResult` | нет |
| `gate(user_id, *, language_code, first_name, username, is_premium, fail_open=True)` | `GET /v1/gate` | `GateResult` | нет — пропускает |
| `gate_check(user_id)` | `POST /v1/gate/check` | `GateResult` | да |
| `show_ad(user_id, *, language_code, is_premium)` | `POST /v1/ads/show` | `AdShowResult` | **нет** |
| `events(after_sequence=0)`, `iter_events(after_sequence=0)` | `GET /v1/events` | `list[Event]`, итератор | да |
| `set_webhook(url)` | `PUT /v1/webhook` | `WebhookConfig` | нет |
| `webhook_status()` | `GET /v1/webhook` | `WebhookStatus` | да |
| `delete_webhook()` | `DELETE /v1/webhook` | `WebhookConfig` | да |
| `test_webhook()` | `POST /v1/webhook/test` | `WebhookTestResult` | нет |
| `sandbox_run(send_webhook=False)` | `POST /v1/sandbox/run` | `dict` | нет |
| `webhook_history()` | `GET /v1/webhook/history` | `list[dict]` | да |
| `webhook_replay(sequence)` | `POST /v1/webhook/replay/{sequence}` | `dict` | нет |
| `self_test()` | `GET /v1/self-test` | `SelfTest` | да |
| `stats()` | `GET /v1/factory/child/stats` | `BotStats` | да |

### Фабрика ботов — `BoostlyFactory` / `AsyncBoostlyFactory`

| Метод | Маршрут | Возвращает | Повтор |
|---|---|---|---|
| `bots(*, offset, limit, status, activity)`, `iter_bots(...)` | `GET /v1/factory/bots` | `FactoryBotPage`, итератор | да |
| `connect(bot_token, *, consent, **settings)` | `POST /v1/factory/bots` | `ConnectResult` | **нет** |
| `bot(bot_id)` | `GET /v1/factory/bots/{bot_id}` | `FactoryBot` | да |
| `update(bot_id, *, is_active, **settings)` | `PATCH /v1/factory/bots/{bot_id}` | `FactoryBot` | да |
| `bot_sources(bot_id)` | `GET /v1/factory/bots/{bot_id}/sources` | `list[BotSource]` | да |
| `set_bot_source(bot_id, provider, enabled)` | `PATCH /v1/factory/bots/{bot_id}/sources/{provider}` | `list[BotSource]` | да |
| `bot_stats(bot_id)` | `GET /v1/factory/bots/{bot_id}/stats` | `BotStats` | да |
| `bot_self_test(bot_id)` | `GET /v1/factory/bots/{bot_id}/self-test` | `SelfTest` | да |
| `rotate_key(bot_id)` | `POST /v1/factory/bots/{bot_id}/api-key` | `ApiKey` | **нет** |

Настройки: `max_tasks` (1–30), `refresh_seconds` (60–604800), `only_channels`, `op_enabled`, `op_tasks` (1–10),
`min_price`, `excluded_topics`, `excluded_offers`, `direct_task_links`, `smart_order`.

### API рекламодателя — `BoostlyAdvertiser` / `AsyncBoostlyAdvertiser`

| Метод | Маршрут | Возвращает | Повтор |
|---|---|---|---|
| `balance()` | `GET /balance` | `Balance` | да |
| `history()` | `GET /history` | `list[HistoryEntry]` | да |
| `transfer_recipient(recipient)` | `GET /balance/transfer-recipient` | `TransferRecipient` | да |
| `transfer(recipient_telegram_id, amount_minor, *, idempotency_key)` | `POST /balance/transfers` | `Transfer` | **никогда** |
| `campaigns_meta()` | `GET /campaigns/meta` | `CampaignsMeta` | да |
| `campaigns()` | `GET /campaigns` | `list[Campaign]` | да |
| `campaign(campaign_id)` | `GET /campaigns/{id}` | `Campaign` | да |
| `create_campaign(*, kind, price_minor, budget_minor, limit_total, ...)` | `POST /campaigns` | `CampaignCreated` | **никогда** |
| `edit_campaign(campaign_id, *, title, topic, price_minor, budget_minor, limit_total)` | `PATCH /campaigns/{id}` | `Status` | да |
| `delete_campaign(campaign_id)` | `DELETE /campaigns/{id}` | `Status` | нет |
| `set_campaign_bots(campaign_id, platform_ids)` | `POST /campaigns/{id}/bots` | `list[str]` | да |
| `spread_campaign(campaign_id, days)` | `POST /campaigns/{id}/spread` | `int` (дневной лимит) | да |
| `fund_campaign(campaign_id, amount_minor, *, idempotency_key)` | `POST /campaigns/{id}/fund` | `CampaignFunding` | **никогда** |
| `set_campaign_link(campaign_id, link="")` | `POST /campaigns/{id}/link` | `str` | да |
| `set_campaign_state(campaign_id, status)` | `POST /campaigns/{id}/state` | `Status` | **нет** |
| `catalog()` | `GET /catalog` | `list[CatalogItem]` | да |
| `set_catalog_cart(platform_ids)` | `POST /catalog/cart` | `list[str]` | да |
| `factory_key_status()`, `issue_factory_key()`, `revoke_factory_key()` | `GET`, `POST`, `DELETE /factory/key` | | да, **нет**, да |

Помощники: `rewardable()`, `verify_webhook()`, `parse_webhook()`, `minor_to_usd()`, `usd_to_minor()`, `format_usd()`.

Каждая модель хранит полный JSON-ответ в `.raw`; `model["field"]` и `model.get("field")` читают его, поэтому новое
поле API доступно сразу, даже если SDK о нём ещё не знает.

## Награда пользователю

```python
result = boostly.check(user_id, task_id)
if result.rewardable:  # статус "confirmed", оплачиваемое и не задание ОП
    give_reward_once(user_id, result.id)
elif result.status == "verification_error":
    ...  # Telegram или сеть не ответили: попросите нажать «Проверить» позже
elif result.refresh_tasks:
    ...  # задание закончилось: уберите кнопку и покажите новый список
```

- Награда **одна на id задания**: кнопка и событие `task.confirmed` могут сообщить об одном задании дважды.
- Статусы: `confirmed`, `incomplete` (с `code="open_required"` — пользователь не открыл задание по кнопке),
  `pending`, `verification_error`, `rejected`, `unavailable`, `reverted`, `not_counted`.
- Держите награду замороженной 3 дня или до `release_at`; забирайте при `rejected`, `not_counted` и
  `task.reverted`. Подробно — в [инструкции](https://www.boostlyofficial.online/docs), раздел «Награда пользователю».

## Обязательная подписка

```python
gate = boostly.gate(user.id, language_code=user.language_code)
if not gate.access:
    show(gate.text, buttons=[(t.title, t.url) for t in gate.tasks] + [("Проверить", "gate-check")])
else:
    answer_normally()
```

При любой ошибке Boostly — сеть, таймаут, лимит, ошибка сервера, отклонённый ключ или неожиданный ответ — `gate()`
пропускает пользователя (`access=True, fail_open=True`), как просит API, и не повторяется: бот не ждёт дольше одного
таймаута. Ошибки, которые сами не пройдут (например, отозванный ключ), пишутся в лог `boostly` как предупреждения.
`fail_open=False` вернёт ошибку. Кнопка «Проверить» вызывает `boostly.gate_check(user_id)`.

## События и вебхуки

Опрашивайте ленту раз в 15–60 секунд или получайте те же события вебхуком:

```python
last = load_last_sequence()
for event in boostly.iter_events(after_sequence=last):
    if boostly.rewardable(event):  # "task.confirmed", оплачиваемое, не ОП
        give_reward_once(event.payload["telegram_user"], event.task_id)
    save_last_sequence(event.sequence)  # события могут повторяться: убирайте дубли по event.id
```

```python
config = boostly.set_webhook("https://your-bot.example/boostly")
store_secret(config.webhook_secret)  # показывается один раз; при каждом вызове новый

# в обработчике запроса, с СЫРЫМ телом:
event = boostly.parse_webhook(raw_body, request.headers, webhook_secret)  # иначе WebhookSignatureError
```

`verify_webhook(body, headers, secret)` проверяет `X-Boostly-Signature` (HMAC-SHA256 от `timestamp.body`) за
постоянное время и отклоняет запросы старше 5 минут. Пример приёма: [`examples/webhook_receiver.py`](https://github.com/Boostly-Official/boostly-python/blob/main/examples/webhook_receiver.py).

## Деньги

Суммы — целые числа в **минимальных единицах: 1 единица = 1/10000 USD** (`price_unit` в ответах). Не используйте
`float`:

```python
from boostly import format_usd, minor_to_usd, usd_to_minor

usd_to_minor("5.50")  # 55000
minor_to_usd(12345)  # Decimal('1.2345')
format_usd(500)  # '$0.05'
```

`usd_to_minor(0.1)` вызывает `TypeError`: `float` запрещён намеренно. Суммы в денежных методах — `int` в
минимальных единицах, от 1 до 10¹².

## Ошибки

Любая ошибка — `boostly.BoostlyError` с полями `code`, `status`, `retryable`, `retry_after`, `method`, `path`, а у
денежных операций — `idempotency_key`. В тексте ошибок никогда нет ключей, заголовков и тела запроса.

| Исключение | Когда | `retryable` |
|---|---|---|
| `BoostlyConnectionError` | нет интернета, DNS (`dns_error`), TLS (`tls_error`), соединение отклонено или оборвано | да (непроверяемый сертификат — нет) |
| `BoostlyTimeoutError` | таймаут соединения, чтения, записи или пула | да |
| `BadRequestError` | HTTP 400 | нет |
| `AuthenticationError` | HTTP 401: нет ключа, неверный или отозванный ключ, заблокированный аккаунт | нет |
| `PermissionDeniedError` | HTTP 403 | нет |
| `NotFoundError` | HTTP 404: нет такого задания, кампании или бота у этого ключа | нет |
| `ConflictError` | HTTP 409: текущее состояние не позволяет (`code` объясняет: `task_expired`, `webhook_not_set`…) | нет |
| `InsufficientFundsError` | HTTP 409 `insufficient_funds` | нет |
| `IdempotencyConflictError` | HTTP 409 `idempotency_conflict`: ключ уже использован для другого запроса | нет |
| `ValidationError` | HTTP 422; `fields` — отклонённые поля | нет |
| `RateLimitError` | HTTP 429 (`rate_limited`, `busy`); подождите `retry_after` секунд | да |
| `ServerError` | HTTP 5xx, включая страницы прокси (502, 522) | да |
| `UnexpectedResponseError` | не JSON, пустой ответ или структура, которую эта версия SDK не понимает | нет |
| `UnexpectedRedirectError` | ответ 3xx: редиректы не выполняются | нет |
| `WebhookSignatureError` | вебхук с неверной подписью, временем или телом | нет |

Неверные аргументы (`limit=0`, сумма `float`, неизвестный `kind`) вызывают `ValueError` / `TypeError` до запроса.

```python
import boostly

try:
    result = client.check(user_id, task_id)
except boostly.RateLimitError as error:
    reply(f"Слишком часто, попробуйте через {int(error.retry_after or 5)} с")
except boostly.AuthenticationError:
    alert_admin("Ключ Boostly неверный или отозван")
except boostly.BoostlyConnectionError:
    reply("Boostly недоступен, попробуйте через минуту")
except boostly.BoostlyError as error:
    log.warning("Boostly отказал: %s", error.code)
```

## Повторы и безопасность денег

`check()` и `check_many()` не повторяются автоматически. Для них стандартный таймаут SDK — 15 секунд; явно заданный таймаут или переданный HTTP-клиент сохраняют свои настройки.

По умолчанию SDK делает до 3 попыток с экспоненциальной задержкой и джиттером (0,5 с, 1 с, … не больше 8 с) и
соблюдает `Retry-After` до 30 секунд; более долгое ожидание передаётся вам в `RateLimitError.retry_after`.
Повторяются только:

- запросы, которые не могут ничего изменить дважды, — чтение, проверки ОП, изменение настроек (столбец «Повтор»).

Остальное SDK сам не повторяет ни при какой ошибке — даже если не удалось открыть соединение. Тогда
`BoostlyConnectionError.sent` равно `False`: запрос точно не дошёл до Boostly.

**Переводы, пополнение и создание кампаний, показы, закрытие кампании, подключение бота и перевыпуск ключа SDK сам
никогда не повторяет.** `transfer()`, `fund_campaign()` и `create_campaign()` всегда отправляют `Idempotency-Key`.
После сетевой ошибки повторите вызов сами с тем же ключом — Boostly вернёт первый результат, а не переведёт деньги и
не создаст кампанию второй раз:

```python
try:
    done = advertiser.transfer(recipient_id, amount_minor)
except boostly.BoostlyConnectionError as error:
    done = advertiser.transfer(recipient_id, amount_minor, idempotency_key=error.idempotency_key)
```

```python
from boostly import Boostly, RetryPolicy

patient = Boostly(retry=RetryPolicy(max_attempts=5, backoff=1.0, max_backoff=10.0))
strict = Boostly(retry=False)  # без повторов
```

## Настройки

```python
import httpx
from boostly import AsyncBoostly

client = AsyncBoostly(
    "PLATFORM_KEY",  # или BOOSTLY_API_KEY
    base_url="https://www.boostlyofficial.online",  # только https (http — только для localhost)
    timeout=10.0,  # секунды или httpx.Timeout(10, connect=5)
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    user_agent="my-bot/1.0",  # добавляется к User-Agent SDK
)
```

- Один клиент переиспользует соединения: создайте его один раз и используйте везде (безопасно из потоков и задач asyncio).
- `http_client=` принимает ваш `httpx.Client` / `httpx.AsyncClient` (прокси, свой CA); SDK его не закрывает.
- Клиент, созданный SDK, всегда проверяет TLS-сертификаты и не выполняет редиректы, поэтому ключ не уходит на чужой хост.
- Логи: `logging.getLogger("boostly")` пишет одну DEBUG-строку на запрос (метод, путь, итог, время) — без ключей,
  тел запросов и id пользователей.
- Ответы больше 8 МиБ отклоняются (`response_too_large`).

## API рекламодателя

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
    print(made.id, made.status)  # "pending": модерация; бюджет резервируется при одобрении
```

Типы кампаний: `channel` (`channel_ref` или `channel_id`; бот Boostly должен быть администратором), `bot`
(`bot_token`, при желании `bot_link`), `link` (`link`), `folder` (`link` на `t.me/addlist/…` и `channel_ref` одного
канала из папки).

## Фабрика ботов

```python
from boostly import BoostlyFactory

with BoostlyFactory() as factory:  # BOOSTLY_FACTORY_KEY
    result = factory.connect(bot_token, consent=True, max_tasks=5)
    if result.created:
        save_platform_key(result.bot.bot_id, result.api_key)  # показывается один раз
    for bot in factory.iter_bots(status="active"):
        print(bot.username, factory.bot_stats(bot.bot_id).earned_minor)
```

`consent=True` подтверждает, что владелец бота принимает условия Boostly для этого бота.

## Частые вопросы

**Какие версии Python поддерживаются?** 3.10, 3.11, 3.12, 3.13 и 3.14.

**Sync или async?** Async (`AsyncBoostly`) — для aiogram, python-telegram-bot и другого кода на asyncio; sync
(`Boostly`) — для скриптов, потоков, Django и Flask. Оба отправляют одинаковые запросы.

**Может ли повтор списать деньги дважды?** Нет. SDK никогда сам не повторяет денежные операции, а ваш повтор с тем же
`idempotency_key` возвращает первый результат.

**Что если Boostly недоступен или ответил ошибкой во время проверки ОП?** `gate()` пропускает пользователя (`fail_open=True`).

**Где поле, которое SDK ещё не знает?** В `model.raw` (или `model["field"]`).

**Я использовал прежний клиент одним файлом с сайта (`/sdk/boostly.py`).** Названия методов те же; ответы теперь —
типизированные модели (`page.tasks`, `result.status`), а `page["tasks"]` по-прежнему работает. `BoostlyFactory`
больше не наследует методы площадки, а `connect()` требует `consent=True`. Подробнее — в [CHANGELOG](https://github.com/Boostly-Official/boostly-python/blob/main/CHANGELOG.md).

**Есть ли песочница?** Отдельная песочница не документирована. Не проверяйте денежные операции на рабочем сервере
реальными деньгами.

## Безопасность

Об уязвимостях сообщайте приватно — см. [SECURITY.md](https://github.com/Boostly-Official/boostly-python/blob/main/SECURITY.md). Не публикуйте ключ API в репозитории, issue,
Mini App или другом клиентском коде.

## Участие

См. [CONTRIBUTING.md](https://github.com/Boostly-Official/boostly-python/blob/main/CONTRIBUTING.md). SDK строго следует публичному API и не добавляет методов, которых нет в API Boostly.

## Лицензия

SDK распространяется по [лицензии MIT](https://github.com/Boostly-Official/boostly-python/blob/main/LICENSE). Лицензия относится только к SDK, а не к сервису Boostly.

<p align="center">
  <a href="https://www.boostlyofficial.online/">boostlyofficial.online</a> ·
  <a href="https://t.me/boostly_official_bot">Бот Boostly</a> ·
  <a href="https://t.me/boostly_news">Новости Boostly</a>
</p>
