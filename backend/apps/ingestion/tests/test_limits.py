from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.cache import cache, caches
from django.test import override_settings

from apps.ingestion.exceptions import SourceRateLimitExceeded
from apps.ingestion.limits import check_source_rate_limit


def test_redis_concurrent_requests_after_expiry_share_one_window():
    source = SimpleNamespace(pk=uuid4(), rate_limit_per_minute=3)
    key = f"placecheck:source-rate:{source.pk}"
    cache.set(key, 99, timeout=0)
    barrier = Barrier(8)

    def request():
        barrier.wait(timeout=10)
        try:
            check_source_rate_limit(source)
            return True
        except SourceRateLimitExceeded:
            return False

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted = list(pool.map(lambda _: request(), range(8)))
        assert sum(accepted) == 3
        assert cache.get(key) == 8
        redis_key = cache.make_and_validate_key(key)
        client = cache._cache.get_client(redis_key, write=True)
        assert 0 < client.pttl(redis_key) <= 60000
    finally:
        cache.delete(key)


def test_redis_preserves_existing_expiry_and_repairs_missing_expiry():
    source = SimpleNamespace(pk=uuid4(), rate_limit_per_minute=5)
    key = f"placecheck:source-rate:{source.pk}"
    redis_key = cache.make_and_validate_key(key)
    client = cache._cache.get_client(redis_key, write=True)
    try:
        cache.set(key, 1, timeout=15)
        check_source_rate_limit(source)
        assert cache.get(key) == 2
        assert 0 < client.pttl(redis_key) <= 15000

        cache.set(key, 2, timeout=None)
        check_source_rate_limit(source)
        assert cache.get(key) == 3
        assert 0 < client.pttl(redis_key) <= 60000
    finally:
        cache.delete(key)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_local_cache_retries_without_overwriting_concurrent_initializer():
    source = SimpleNamespace(pk=uuid4(), rate_limit_per_minute=2)
    key = f"placecheck:source-rate:{source.pk}"
    cache.set(key, 1, timeout=60)
    original_increment = cache.incr

    def expire_and_reinitialize(key):
        cache.delete(key)
        assert cache.add(key, 2, timeout=60)
        raise ValueError("expired before increment")

    try:
        with patch.object(caches["default"], "incr") as mocked:
            # Only the first call simulates expiration; the retry counts normally.
            def increment(key):
                if mocked.call_count == 1:
                    return expire_and_reinitialize(key)
                return original_increment(key)
            mocked.side_effect = increment
            with pytest.raises(SourceRateLimitExceeded):
                check_source_rate_limit(source)
        assert cache.get(key) == 3
    finally:
        cache.delete(key)
