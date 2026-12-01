"""Traffic generator: steady checkouts from a pool of client addresses, normal logins, and — while the
security_anomaly fault is active — a burst of failed logins from one address."""

import asyncio
import os
import random

import httpx

GATEWAY = os.environ.get("GATEWAY_URL", "http://api-gateway:8000")
CONTROLLER = os.environ.get("CONTROLLER_URL", "http://controller:8000")
RPS = float(os.environ.get("LOAD_RPS", "8"))
CLIENTS = [f"10.20.{random.randint(0, 9)}.{random.randint(1, 254)}" for _ in range(40)]
ATTACKER = "203.0.113.66"


async def checkout(client: httpx.AsyncClient) -> None:
    ip = random.choice(CLIENTS)
    try:
        await client.post(
            f"{GATEWAY}/checkout",
            headers={"authorization": f"Bearer user-u{random.randint(1, 500)}", "x-forwarded-for": ip},
            timeout=10,
        )
    except httpx.HTTPError:
        pass


async def login(client: httpx.AsyncClient, ip: str, good: bool) -> None:
    try:
        await client.post(
            f"{GATEWAY}/login",
            json={"user": f"u{random.randint(1, 500)}", "password": "correct-horse" if good else "guess"},
            headers={"x-forwarded-for": ip},
            timeout=5,
        )
    except httpx.HTTPError:
        pass


async def main() -> None:
    attack = False
    inflight: set[asyncio.Task[None]] = set()
    async with httpx.AsyncClient() as client:
        tick = 0
        while True:
            if tick % 20 == 0:
                try:
                    attack = (
                        "security_anomaly" in (await client.get(f"{CONTROLLER}/faults", timeout=2)).json()["active"]
                    )
                except (httpx.HTTPError, ValueError, KeyError):
                    pass
            # fire and forget, like real users: a slow backend does not slow the arrival of new requests
            jobs = [checkout(client) for _ in range(max(1, int(RPS / 2)))]
            jobs.append(login(client, random.choice(CLIENTS), good=random.random() > 0.05))
            if attack:
                jobs += [login(client, ATTACKER, good=False) for _ in range(15)]
            for job in jobs:
                if len(inflight) < 300:
                    task = asyncio.create_task(job)
                    inflight.add(task)
                    task.add_done_callback(inflight.discard)
                else:
                    job.close()
            tick += 1
            await asyncio.sleep(0.5)


if __name__ == "__main__":
    asyncio.run(main())
