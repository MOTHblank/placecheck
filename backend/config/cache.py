from django.core.cache.backends.redis import RedisCache


# Redis executes the whole script atomically, including expiry initialization.
# Also repair a counter without a TTL left by the previous implementation.
_INCREMENT_WINDOW = """
local current = redis.call('INCR', KEYS[1])
if redis.call('PTTL', KEYS[1]) == -1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return current
"""


class WindowRedisCache(RedisCache):
    def increment_window(self, key, timeout):
        key = self.make_and_validate_key(key)
        client = self._cache.get_client(key, write=True)
        return client.eval(_INCREMENT_WINDOW, 1, key, timeout)
