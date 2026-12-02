import time

import pytest

from utils import cache as cache_mod
from utils.cache import cached, get_cache, ran_recently


def test_cached_returns_fresh_value_and_canonical_keys():
    calls = []

    @cached(ttl=60)
    def fetch(a, b=2):
        calls.append((a, b))
        return a + b

    assert fetch(1) == 3
    assert fetch(1, 2) == 3
    assert fetch(a=1, b=2) == 3
    assert calls == [(1, 2)]


def test_stale_value_served_on_error(monkeypatch):
    state = {"fail": False}

    @cached(ttl=1)
    def fetch():
        if state["fail"]:
            raise RuntimeError("api down")
        return "value"

    assert fetch() == "value"
    state["fail"] = True
    real_time = time.time
    monkeypatch.setattr(cache_mod.time, "time", lambda: real_time() + 10)  # entry is now expired
    assert fetch() == "value"


def test_error_without_stale_value_propagates():
    @cached(ttl=60)
    def fetch():
        raise RuntimeError("api down")

    with pytest.raises(RuntimeError):
        fetch()


def test_ran_recently_marks_once():
    get_cache().clear()
    assert ran_recently("job", 60) is False
    assert ran_recently("job", 60) is True
