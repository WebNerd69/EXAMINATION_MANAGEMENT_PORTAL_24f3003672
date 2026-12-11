import json
from hashlib import sha256
from flask import current_app

# get cached data
def cache_get(key):
    try:
        redis_client = current_app.extensions["redis"]
        data = redis_client.get(key)

        if data:
            return json.loads(data)

        return None

    except Exception:
        return None


# store data in cache
def cache_set(key, data, expiry=300):
    try:
        redis_client = current_app.extensions["redis"]
        redis_client.set(
            key,
            json.dumps(data),
            ex=expiry
        )

    except Exception:
        pass


def cache_key(prefix, **params):
    if not params:
        return prefix

    encoded = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return f"{prefix}:{sha256(encoded.encode()).hexdigest()}"


# delete cached data
def cache_delete(pattern):
    try:
        redis_client = current_app.extensions["redis"]
        keys = list(redis_client.scan_iter(match=pattern))

        if keys:
            redis_client.delete(*keys)

    except Exception:
        pass


def cache_clear(patterns):
    for pattern in patterns:
        cache_delete(pattern)
