import argparse
import asyncio
import statistics
import time
import uuid

import httpx

from app.seed import PASSWORD

EVERY_SECONDS = 4
HOME = ("/api/today", "/api/loop", "/api/bags")


async def owner(client: httpx.AsyncClient, n: int) -> dict:
    who = {"email": f"load-{uuid.uuid4().hex}@checks.example", "password": PASSWORD}
    who |= {"name": f"Load {n}", "kind": "business", "area": "Smithfield"}
    made = await client.post("/api/auth/register", json=who)
    made.raise_for_status()
    headers = {"Authorization": f"Bearer {made.json()['token']}"}
    r = await client.post("/api/listings/draft", data={"text": f"{n + 1} pallets"}, headers=headers)
    r.raise_for_status()
    return headers


async def home_open(client, headers: dict, wait: float, until: float, took: list, failed: list):
    await asyncio.sleep(wait)
    while time.monotonic() < until:
        started = time.monotonic()
        for path in HOME:
            sent = time.monotonic()
            try:
                (await client.get(path, headers=headers)).raise_for_status()
                took.append(time.monotonic() - sent)
            except httpx.HTTPError as error:
                failed.append(type(error).__name__)
        await asyncio.sleep(max(0, EVERY_SECONDS - (time.monotonic() - started)))


async def run(url: str, owners: int, seconds: int) -> str:
    limits = httpx.Limits(max_connections=owners)
    async with httpx.AsyncClient(base_url=url, timeout=30, limits=limits) as client:
        signed_in = [await owner(client, n) for n in range(owners)]
        took, failed, until = [], [], time.monotonic() + seconds
        await asyncio.gather(
            *(
                home_open(client, headers, EVERY_SECONDS * n / owners, until, took, failed)
                for n, headers in enumerate(signed_in)
            )
        )
    middle, high = statistics.median(took), statistics.quantiles(took, n=20)[-1]
    rate = len(took) / seconds
    return (
        f"{owners} owners with Home open for {seconds} s: {rate:.0f} calls a second, "
        f"median {middle * 1000:.0f} ms, 95th percentile {high * 1000:.0f} ms, "
        f"slowest {max(took) * 1000:.0f} ms, {len(failed)} failed"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Keep Home open for many owners at once.")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--owners", type=int, default=100)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    print(asyncio.run(run(args.url, args.owners, args.seconds)))
