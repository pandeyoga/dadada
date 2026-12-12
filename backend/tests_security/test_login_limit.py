import os
import secrets

EMAIL = "sales@sipro.co.id"


def _bad():
    return {"email": EMAIL, "password": "salah-" + secrets.token_hex(4)}


async def test_t01_login_failures_rate_limited(client):
    assert [(await client.post("/api/auth/login", json=_bad())).status_code for _ in range(10)] == [401] * 10
    good = {"email": EMAIL, "password": os.environ["DEMO_USER_PASSWORD"]}
    r = await client.post("/api/auth/login", json=good)
    assert r.status_code == 429 and "Retry-After" in r.headers


async def test_login_success_clears_failure_counter(client):
    for _ in range(3):
        assert (await client.post("/api/auth/login", json=_bad())).status_code == 401
    good = {"email": EMAIL, "password": os.environ["DEMO_USER_PASSWORD"]}
    assert (await client.post("/api/auth/login", json=good)).status_code == 200
    assert [(await client.post("/api/auth/login", json=_bad())).status_code for _ in range(10)] == [401] * 10


async def test_t01_concurrent_wrong_logins_are_capped(client):
    import asyncio
    from collections import Counter
    rs = await asyncio.gather(*[client.post("/api/auth/login", json=_bad()) for _ in range(40)])
    c = Counter(r.status_code for r in rs)
    assert c[401] <= 10 and c[429] == 40 - c[401] and c[401] + c[429] == 40
