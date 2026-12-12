"""Quick start, synchronous: tasks for one user, the «Check» button, the reward rule.

Run: BOOSTLY_API_KEY=... python examples/quickstart_sync.py 123456789
"""

from __future__ import annotations

import sys
from typing import Callable, List, Tuple

import boostly

Buttons = List[Tuple[str, str]]


def task_buttons(client: boostly.Boostly, user_id: int, language_code: str = "en") -> Buttons:
    """Buttons for one user: text and link exactly as Boostly gives them."""
    page = client.tasks(user_id, language_code=language_code)
    return [(task.title, task.url) for task in page.tasks]


def on_check_button(
    client: boostly.Boostly, user_id: int, task_id: str, give_reward_once: Callable[[int, str], None]
) -> str:
    """What the bot answers when the user presses «Check»."""
    try:
        result = client.check(user_id, task_id)
    except boostly.RateLimitError as error:
        return f"Too many checks, try again in {int(error.retry_after or 5)} s."
    except boostly.BoostlyConnectionError:
        return "Boostly is not reachable right now, try again in a minute."
    if result.rewardable:
        give_reward_once(user_id, result.id)  # keep given rewards by task id: never twice
        return "Done! Reward added."
    if result.status == "verification_error":
        return "Could not check right now, press «Check» again in a minute."
    return "Not done yet: open the task and press «Check» again."


def main() -> None:
    user_id = int(sys.argv[1])
    with boostly.Boostly() as client:  # reads BOOSTLY_API_KEY
        for title, url in task_buttons(client, user_id):
            print(f"{title}: {url}")


if __name__ == "__main__":
    main()
