"""Receive Boostly events by webhook (FastAPI). Verify the signature on the raw body; answer 2xx quickly.

pip install boostly-sdk fastapi uvicorn
Run: BOOSTLY_WEBHOOK_SECRET=whsec_... uvicorn examples.webhook_receiver:app
"""

from __future__ import annotations

import os
from typing import Callable, Set

from fastapi import FastAPI, Request, Response

import boostly

processed: Set[str] = set()  # use your database: events can arrive more than once


def handle_event(event: boostly.Event, give_reward_once: Callable[[int, str], None]) -> None:
    if event.id in processed:
        return
    processed.add(event.id)
    user = event.payload.get("telegram_user")
    if boostly.rewardable(event) and isinstance(user, int) and event.task_id:
        give_reward_once(user, event.task_id)
    elif event.type in ("task.reverted", "task.not_counted"):
        pass  # take the reward back if it is still frozen


def create_app(give_reward_once: Callable[[int, str], None]) -> FastAPI:
    app = FastAPI()

    @app.post("/boostly")
    async def boostly_webhook(request: Request) -> Response:
        body = await request.body()  # the raw bytes: verify before parsing
        try:
            event = boostly.parse_webhook(body, request.headers, os.environ["BOOSTLY_WEBHOOK_SECRET"])
        except boostly.WebhookSignatureError:
            return Response(status_code=400)
        handle_event(event, give_reward_once)
        return Response(status_code=204)

    return app


app = create_app(lambda user_id, task_id: print("reward", user_id, task_id))
