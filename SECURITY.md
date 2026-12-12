# Security policy

## Supported versions

| Version | Security fixes |
|---|---|
| 1.x | yes |

## Reporting a vulnerability

Please report vulnerabilities **privately**. Do not open a public issue.

1. Open the repository's **Security** tab and choose **Report a vulnerability**
   (GitHub private vulnerability reporting).
2. If that is not available to you, write to the Boostly support in
   [@boostly_official_bot](https://t.me/boostly_official_bot) and ask for a private contact for a security report.

Include the SDK version, your Python version, what an attacker can do, and the smallest example that shows it.
**Never send a real API key, webhook secret or bot token**, and never include other people's data.

We confirm that we received the report, investigate it, and publish a fix and an advisory. Please give us reasonable
time to release the fix before you disclose the issue publicly.

This policy covers the code in this repository. For an issue in the Boostly service itself (the API, the bot or the
website), use the same private channels.

## What the SDK does to protect you

- TLS certificates are always verified by the client the SDK creates.
- Redirects are never followed, so the `Authorization` header is never sent to another host.
- The base URL must be `https` (plain `http` only for `localhost`) and must not contain a user name, password,
  query or fragment.
- Keys are never shown in `repr()`, error messages or logs. Webhook secrets and new bot keys are hidden in `repr()`.
- Secrets that the server echoes back are replaced by `[redacted]` in errors (`code`, `body`, `fields`, redirect
  `location`), and the exception chain holds no request with an `Authorization` header.
- Calls that change state (money included) are never repeated automatically, and money operations always carry an
  idempotency key.
- Webhook signatures are compared in constant time, and signed requests older than 5 minutes are refused.
- Answers larger than 8 MiB are refused.

If you pass your own `http_client=`, its TLS, proxy and redirect settings are yours to keep safe. The SDK still asks
it not to follow redirects.

## Keeping your keys safe

- Keep keys on your server: in environment variables (`BOOSTLY_API_KEY`, `BOOSTLY_FACTORY_KEY`,
  `BOOSTLY_ADVERTISER_KEY`) or a secret manager.
- Never put a key in a Mini App, a web page, a mobile app or a public repository.
- The personal key (`/api_key`) controls your whole account, including money. Give each bot its own platform key
  instead.
- If a key leaks, replace it at once: a platform key with `rotate_key()` or in the bot's settings, the factory key
  with «Ключ фабрики» / `/factory_key` (or `revoke_factory_key()`). For the personal key, contact the Boostly support
  in [@boostly_official_bot](https://t.me/boostly_official_bot).
