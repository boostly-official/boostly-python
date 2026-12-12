"""Run against an installed boostly-sdk (not the source tree) to prove the package works after `pip install`.

    python -I scripts/smoke_test.py 1.0.0

Makes no network request: every answer comes from an in-memory transport.
"""

from __future__ import annotations

import asyncio
import sys
from importlib import metadata
from pathlib import Path

import httpx

import boostly

TASKS = {"tasks": [{"id": "t1", "title": "Channel", "url": "https://t.me/example", "kind": "channel"}]}


def answer(request: httpx.Request) -> httpx.Response:
    assert request.url.host == "www.boostlyofficial.online"
    assert request.headers["authorization"] == "Bearer smoke-test-key-0000"
    return httpx.Response(200, json=TASKS)


def main(expected_version: str) -> None:
    installed = Path(boostly.__file__).resolve()
    assert "site-packages" in installed.parts, f"imported from the source tree: {installed}"
    assert boostly.__version__ == expected_version == metadata.version("boostly-sdk"), boostly.__version__
    assert (installed.parent / "py.typed").is_file()

    with boostly.Boostly("smoke-test-key-0000", http_client=httpx.Client(transport=httpx.MockTransport(answer))) as c:
        assert c.tasks(1).tasks[0].title == "Channel"

    async def run() -> None:
        transport = httpx.MockTransport(answer)
        async with boostly.AsyncBoostly("smoke-test-key-0000", http_client=httpx.AsyncClient(transport=transport)) as c:
            assert (await c.tasks(1)).tasks[0].url == "https://t.me/example"

    asyncio.run(run())
    assert boostly.usd_to_minor("1.5") == 15000
    print(f"ok: boostly-sdk {boostly.__version__} from {installed.parent}")


if __name__ == "__main__":
    main(sys.argv[1])
