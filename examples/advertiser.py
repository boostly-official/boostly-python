"""Advertiser API: balance, a campaign, and a safe repeat of a money call after a network error.

Run: BOOSTLY_ADVERTISER_KEY=... python examples/advertiser.py
"""

from __future__ import annotations

import boostly


def create_link_campaign(client: boostly.BoostlyAdvertiser, link: str, budget_usd: str) -> boostly.CampaignCreated:
    """Create a campaign at the cheapest price tier. A network error is repeated with the same key, so Boostly
    returns the first campaign instead of creating a second one."""
    meta = client.campaigns_meta()
    price = min(tier.price_minor for tier in meta.price_tiers)
    budget = boostly.usd_to_minor(budget_usd)  # exact: "5.50" -> 55000
    kwargs = dict(kind="link", link=link, price_minor=price, budget_minor=budget, limit_total=budget // price)
    try:
        return client.create_campaign(**kwargs)
    except boostly.BoostlyConnectionError as error:
        return client.create_campaign(**kwargs, idempotency_key=error.idempotency_key)


def main() -> None:
    with boostly.BoostlyAdvertiser() as client:  # reads BOOSTLY_ADVERTISER_KEY
        balance = client.balance()
        print("available:", boostly.format_usd(balance.available_minor))
        for campaign in client.campaigns():
            print(campaign.id, campaign.status, boostly.format_usd(campaign.left_minor or 0))


if __name__ == "__main__":
    main()
