from django.core.cache import caches
from django.core.cache.backends.locmem import LocMemCache

from .exceptions import SourceRateLimitExceeded


def check_source_rate_limit(source):
    cache = caches["default"]
    key = f"placecheck:source-rate:{source.pk}"
    if isinstance(cache, LocMemCache):
        # The local cache (used in tests) has an atomic incr. If the key
        # expires before incr, retry add rather than overwriting another caller.
        for _ in range(3):
            if cache.add(key, 1, timeout=60):
                current = 1
                break
            try:
                current = cache.incr(key)
                break
            except ValueError:
                continue
        else:
            raise SourceRateLimitExceeded(f"Rate limit indisponível para source={source.pk}")
    else:
        current = cache.increment_window(key, timeout=60)
    if current > source.rate_limit_per_minute:
        raise SourceRateLimitExceeded(f"Rate limit atingido para source={source.pk}")
