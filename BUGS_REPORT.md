# Self-audit report — boostly-sdk 1.0.0

This report lists the defects found in the SDK while it was being prepared for its first release, and how each one
was fixed. Every fix followed the same steps: write a test that shows the defect, confirm that the test fails, fix
the code, then run the full test suite.

Problems found in the Boostly service itself are not part of this public report. They were reported to the Boostly
team privately, and this task did not change the service.

## Defects found and fixed

### BUG-1 — `parse_webhook` raised the wrong exception for a signed body that is not an event

- **Where:** `boostly.webhooks.parse_webhook`
- **What happened:** a request with a valid signature but a body that is valid JSON and not an event object (for
  example `[]` or `{"sequence": "x"}`) raised `UnexpectedResponseError` instead of `WebhookSignatureError`. A web
  handler that catches only `WebhookSignatureError`, as the documentation says, answered with HTTP 500 instead of
  refusing the request.
- **Test:** `tests/test_models_money_webhooks.py::test_signed_but_unexpected_body` failed before the fix.
- **Fix:** `parse_webhook` now raises `WebhookSignatureError` with `code="invalid_payload"` for any body that is not a
  valid event.

### BUG-2 — `verify_webhook` accepted an `int` as the body

- **Where:** `boostly.webhooks.verify_webhook`
- **What happened:** `bytes(12)` is twelve zero bytes in Python, so passing a number as the body silently verified a
  different body than the one received. An application bug could hide behind a wrong verification result.
- **Test:** `tests/test_models_money_webhooks.py::test_verify_webhook_refuses_a_body_that_is_not_bytes`. The guard was
  written first; the re-audit found that it had no test of its own. The test was added then, and it was confirmed to
  fail with the guard removed and to pass with it.
- **Fix:** the body must be `bytes`, `bytearray`, `memoryview` or `str`. For anything else `verify_webhook` returns
  `False` and `parse_webhook` raises `WebhookSignatureError`.

### Cleanups found by coverage

- An unused helper that masked keys for display was removed. Keys are never formatted into messages at all, so the
  helper was dead code.
- An `else` branch that could not be reached was removed from the redirect handling.
- The `timeout` error message said "between 0 and 600" although `0` is refused. It now says "more than 0 and at most
  600 seconds".

## Re-audit after the fixes

After the fixes, the whole SDK was checked again for the following. The re-audit found two gaps in the tests (no test
for BUG-2, and no test that `rotate_key()` is not repeated); both tests were added. No new defects in the code were
found.

| Area | What was checked | Result |
|---|---|---|
| Money safety | `transfer`, `fund_campaign`, `create_campaign`, `show_ad`, `set_campaign_state`, `delete_campaign`, `connect`, `rotate_key`, `issue_factory_key` are never repeated after a request could have reached the server: timeouts while reading, dropped connections, 5xx, 429 | not repeated (tests in `test_failures.py`) |
| Idempotency | money calls always send `Idempotency-Key`; the key is on the raised error; a repeat with the same key returns the first result | tested against recorded answers |
| Retries | bounded attempts, exponential backoff with jitter, `Retry-After` in seconds and as an HTTP date, long waits are not slept but raised | tested |
| Network errors | DNS, refused connection, TLS, connect/read/write/pool timeouts, dropped connections, broken and partial answers | each maps to one documented exception |
| HTTP errors | 400, 401, 403, 404, 405, 408, 409, 422, 429, 5xx, proxy pages (502, 522), non-JSON and empty bodies, 3xx | each maps to one documented exception |
| Secrets | the key never appears in `repr()`, `str()` of errors, pickled errors, logs or redirect errors | tested |
| TLS and redirects | certificates verified; redirects never followed; `https` required | tested |
| Input validation | ids in URL paths cannot change the path (`/`, `..`, control characters); amounts must be `int` minor units; `float` money refused; `NaN` and infinity refused | tested |
| Resource use | answers over 8 MiB refused while streaming; connections reused; clients close cleanly without `ResourceWarning`; 500 concurrent async calls and 300 threaded calls | tested |
| Sync/async parity | the same methods and signatures in both clients | tested |

## Known limitations

- The SDK checks arguments against the limits documented by the API. If the API changes a limit, the SDK may refuse a
  value that the server would accept until a new SDK version is released.
- When a call that is never repeated (for example `connect()`) loses its answer, the SDK cannot know the result. The
  error says so (`sent` is not `False`), and the caller must check the state before trying again.
- Integration tests run against recorded answers of the real API. They do not call the production service.
