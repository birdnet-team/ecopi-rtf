import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

# Configure before anything imports config.py (it reads the environment at import time).
os.environ["CONFIG_FILE"] = "configs/swamp_config.yaml"
os.environ["API_TOKEN"] = "test-token"
os.environ["ECOPI_API_CONTACT"] = "test@example.org"
os.environ["CACHE_DIR"] = tempfile.mkdtemp(prefix="ecopi-rtf-tests-")
os.environ["OWM_API_KEY"] = ""


@pytest.fixture(autouse=True)
def clear_cache():
    from utils.cache import get_cache

    get_cache().clear()
    yield
    get_cache().clear()


class FakeClient:
    """Stands in for EcoPiClient; records calls and returns canned responses."""

    is_owl = False

    def __init__(self, **responses):
        self.responses = responses
        self.calls = []

    def _respond(self, name, kwargs):
        self.calls.append((name, kwargs))
        value = self.responses.get(name, {})
        return value(**kwargs) if callable(value) else value

    def detections_count(self, **kwargs):
        return self._respond("detections_count", kwargs)

    def time_series(self, **kwargs):
        return self._respond("time_series", kwargs)

    def detections(self, start, end, **kwargs):
        return self._respond("detections", {"start": start, "end": end, **kwargs}) or []

    def latest_recorder_state(self, recorder_field_id, since):
        return self._respond("latest_recorder_state", {"recorder_field_id": recorder_field_id})

    def request_media(self, uid):
        self.calls.append(("request_media", {"uid": uid}))


@pytest.fixture
def fake_api(monkeypatch):
    from utils import data_processor as dp

    def install(**responses):
        client = FakeClient(**responses)
        monkeypatch.setattr(dp, "api", lambda: client)
        return client

    return install
