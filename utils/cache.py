"""Process-safe disk cache shared by all gunicorn workers of one instance.

``@cached(ttl)`` memoizes a function on disk:

* fresh entries (younger than ``ttl``) are returned directly;
* only one process computes a missing/expired entry; the others serve the
  previous value meanwhile, or wait briefly if there is none (prevents a burst
  of identical API calls after a restart);
* if computing fails, the last known value is served (stale-on-error);
* during :func:`warming`, entries that would expire before the next warm-up run
  are refreshed early, so visitors rarely hit an expired entry.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import inspect
import logging
import os
import time

import diskcache

log = logging.getLogger(__name__)

WARM_INTERVAL = 5 * 60  # /cache is expected to be called every 5 minutes
STALE_KEEP = 7 * 24 * 3600  # keep last known values for a week (stale-on-error)

_cache: diskcache.Cache | None = None
_warming = contextvars.ContextVar("warming", default=False)


def get_cache() -> diskcache.Cache:
    global _cache
    if _cache is None:
        import config as cfg

        path = os.path.join(cfg.CACHE_DIR, "data")
        _cache = diskcache.Cache(path, size_limit=512 * 1024**2, timeout=10)
    return _cache


@contextlib.contextmanager
def warming():
    token = _warming.set(True)
    try:
        yield
    finally:
        _warming.reset(token)


def _make_key(name: str, sig: inspect.Signature, args: tuple, kwargs: dict) -> str:
    """Canonical key: positional/keyword/default spellings of the same call map to one entry."""
    bound = sig.bind(*args, **kwargs)
    bound.apply_defaults()

    def norm(v):
        return tuple(map(str, v)) if isinstance(v, list | tuple | set) else v

    return f"{name}(" + ", ".join(f"{k}={norm(v)!r}" for k, v in bound.arguments.items()) + ")"


LOCK_EXPIRE = 90  # seconds; below gunicorn's worker timeout
LOCK_WAIT = 20  # max seconds a request waits for another worker's fetch


def cached(ttl: int, stale_keep: int = STALE_KEEP, key_prefix: str | None = None):
    def decorator(fn):
        name = key_prefix or f"{fn.__module__}.{fn.__qualname__}"
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            cache = get_cache()
            key = _make_key(name, sig, args, kwargs)
            lock_key = "lock:" + key
            # During warm-up, refresh anything that would expire before the next run.
            max_age = max(0, ttl - WARM_INTERVAL - 60) if _warming.get() else ttl

            def lookup():
                entry = cache.get(key)
                return entry if entry is not None and time.time() - entry[0] < max_age else None

            hit = lookup()
            if hit is not None:
                return hit[1]

            deadline = time.time() + LOCK_WAIT
            while not cache.add(lock_key, os.getpid(), expire=LOCK_EXPIRE):
                stale = cache.get(key)
                if stale is not None:
                    return stale[1]  # another worker is refreshing; serve the previous value meanwhile
                if time.time() > deadline:
                    break  # give up waiting and fetch ourselves
                time.sleep(0.2)
                hit = lookup()
                if hit is not None:
                    return hit[1]
            try:
                hit = lookup()  # filled while we acquired the lock?
                if hit is not None:
                    return hit[1]
                try:
                    value = fn(*args, **kwargs)
                except Exception as e:
                    stale = cache.get(key)
                    if stale is not None:
                        log.warning("%s failed (%s); serving value from %ds ago", key, e, time.time() - stale[0])
                        return stale[1]
                    raise
                cache.set(key, (time.time(), value), expire=max(ttl, stale_keep))
                return value
            finally:
                cache.delete(lock_key)

        wrapper.uncached = fn
        return wrapper

    return decorator


@contextlib.contextmanager
def try_lock(name: str, expire: int):
    """Non-blocking cross-process lock; yields True if acquired."""
    cache = get_cache()
    acquired = cache.add("lock:" + name, os.getpid(), expire=expire)
    try:
        yield acquired
    finally:
        if acquired:
            cache.delete("lock:" + name)


def ran_recently(name: str, interval: int) -> bool:
    """True if ``name`` was marked within ``interval`` seconds; marks it otherwise."""
    return not get_cache().add("ran:" + name, time.time(), expire=interval)
