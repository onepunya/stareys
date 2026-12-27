import asyncio

from stareys._engine.socket.query_cache import QueryCache


def test_cache_reuses_value_until_cleared():
    calls = []

    async def fetch():
        calls.append(1)
        return len(calls)

    async def run():
        cache = QueryCache()
        assert await cache.get("k", fetch) == 1
        assert await cache.get("k", fetch) == 1
        cache.clear()
        assert await cache.get("k", fetch) == 2

    asyncio.run(run())


def test_cache_does_not_keep_value_cleared_during_fetch():
    async def run():
        cache = QueryCache()

        async def stale():
            cache.clear()
            return "old"

        async def fresh():
            return "new"

        await cache.get("k", stale)
        assert await cache.get("k", fresh) == "new"

    asyncio.run(run())
