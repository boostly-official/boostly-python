"""Quick start, asyncio: one shared AsyncBoostly for the whole bot, several users at once.

Run: BOOSTLY_API_KEY=... python examples/quickstart_async.py 123456789 987654321
"""

from __future__ import annotations

import asyncio
import sys
from typing import Dict, List

import boostly


async def tasks_for_many(client: boostly.AsyncBoostly, user_ids: List[int]) -> Dict[int, int]:
    """How many tasks each user has, asked in parallel over one connection pool."""
    pages = await asyncio.gather(*(client.tasks(user_id) for user_id in user_ids), return_exceptions=True)
    counts: Dict[int, int] = {}
    for user_id, page in zip(user_ids, pages, strict=True):
        counts[user_id] = len(page.tasks) if isinstance(page, boostly.TaskList) else 0
    return counts


async def main() -> None:
    async with boostly.AsyncBoostly() as client:  # reads BOOSTLY_API_KEY
        print(await tasks_for_many(client, [int(x) for x in sys.argv[1:]]))


if __name__ == "__main__":
    asyncio.run(main())
