# Contributing

Thank you for helping with the Boostly Python SDK.

## Rules

- **The SDK follows the public Boostly API exactly.** Add a method only for a route documented in the
  [API reference](https://www.boostlyofficial.online/docs/api). Never add internal, admin or undocumented routes.
- **Never repeat money operations automatically.** A transfer, a payment or the creation of something stays
  `safe=False` and keeps its idempotency key.
- **No secrets anywhere.** Not in code, tests, fixtures, examples, issues or commit messages. Tests use obvious
  placeholders such as `test-platform-key`.
- **Tests never call the real API.** They use `httpx.MockTransport`; the test suite blocks real network access.
- Do not remove or skip a failing test to make CI green. Fix the code, or explain in the PR why the test is wrong.
- Keep `httpx` the only runtime dependency.
- The sync and async clients must keep the same methods and signatures (a test checks this).

## Setup

```bash
git clone https://github.com/Boostly-Official/boostly-python
cd boostly-python
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Checks

Run all of them before you open a pull request:

```bash
ruff check .
ruff format --check .
mypy
pytest --cov=boostly
```

Coverage must stay at 95% or higher.

## Changing the async client

`src/boostly/_async.py` mirrors `src/boostly/_sync.py`. Change both in the same way. `tests/test_contract.py` fails if
their methods or signatures differ.

## Pull requests

- One topic per pull request, with a test for every behaviour change.
- Add a line to `CHANGELOG.md` under **Unreleased**.
- Update `README.md` and `README.ru.md` when the public API of the SDK changes. Every Python block in the READMEs must
  compile (a test checks this).

## Reporting bugs

Open an issue with the SDK version, the Python version, what you did, what you expected and what happened. Remove
every key, token and user id from logs first. Report security problems privately, as described in
[SECURITY.md](SECURITY.md).

## Releasing (maintainers)

Releases are published by hand with PyPI Trusted Publishing; no token is stored in the repository.

1. Set the version in `src/boostly/_version.py`, move the **Unreleased** notes in `CHANGELOG.md` under it, merge to `main`.
2. Actions → **Release** → Run workflow on `main` with `target: testpypi` and the version. Check the package on TestPyPI.
3. Run it again with `target: pypi`. The publish step waits until a reviewer approves the `pypi` environment.
4. Tag the released commit `vX.Y.Z` and create a GitHub release with the changelog notes.
