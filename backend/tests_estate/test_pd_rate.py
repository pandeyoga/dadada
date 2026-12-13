"""Batas laju jendela tetap Mongo."""

import pytest
from platform_data import errors, rate


async def test_rate_limit(schema):
    for _ in range(3):
        await rate.hit("o", "sos:hh1", limit=3, window_seconds=60)
    with pytest.raises(errors.RateLimited):
        await rate.hit("o", "sos:hh1", limit=3, window_seconds=60)
    import asyncio

    res = await asyncio.gather(*[rate.hit("o", "b2", limit=100, window_seconds=60) for _ in range(10)])
    assert sorted(res) == list(range(1, 11))
