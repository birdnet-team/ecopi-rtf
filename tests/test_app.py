import pytest


@pytest.fixture(scope="module")
def client():
    import app

    app.server.config["TESTING"] = True
    return app.server.test_client()


def test_media_proxy_rejects_foreign_hosts(client, monkeypatch):
    import app

    def no_network(*args, **kwargs):
        raise AssertionError("proxy must not fetch foreign URLs")

    monkeypatch.setattr(app.requests, "get", no_network)
    assert client.get("/media?url=https://evil.example.com/detections/media/x/").status_code == 403
    assert client.get("/tile?url=https://evil.example.com/1/2/3.png").status_code == 403
    resp = client.get("/image?url=http://169.254.169.254/latest/meta-data")
    assert resp.status_code == 200 and resp.mimetype == "image/jpeg"  # placeholder image


def test_media_proxy_never_sends_token(client, monkeypatch):
    import app

    seen = {}

    class Resp:
        status_code = 200
        content = b"ID3"

    def fake_get(url, headers=None, timeout=None, **kwargs):
        seen["url"], seen["headers"], seen["redirects"] = url, headers or {}, kwargs.get("allow_redirects")
        return Resp()

    monkeypatch.setattr(app.requests, "get", fake_get)
    uid = "7c765ea1-6d6f-468c-aebc-632f20ecc0f3"
    resp = client.get(f"/media?url=https://api.ecopi.de/api/v0.1/detections/media/{uid}/")
    assert resp.status_code == 200
    assert seen["url"] == f"https://api.ecopi.de/api/v0.2/detections/media/{uid}/"
    assert "Authorization" not in seen["headers"]
    assert seen["redirects"] is False


def test_api_rejects_unbounded_window(client):
    resp = client.get("/api/detections?from_date=2020-01-01&to_date=2026-01-01")
    assert resp.status_code == 400
    assert "too large" in resp.get_json()["error"]


def test_api_help_and_species(client):
    assert client.get("/api/help").status_code == 200
    data = client.get("/api/species?species=bkcchi&locale=de").get_json()
    assert data["bkcchi"]["common_name"] == "Schwarzkopfmeise"


def test_tile_proxy_only_accepts_plain_tile_paths(client, monkeypatch):
    import app

    monkeypatch.setattr(app.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no fetch")))
    for url in (
        "https://a.tile.openstreetmap.org/1/1/1.png?n=1",
        "https://a.tile.openstreetmap.org/22/1/1.png",
        "https://a.tile.openstreetmap.org/../../etc/passwd",
        "http://a.tile.openstreetmap.org/1/1/1.png",
    ):
        assert client.get("/tile", query_string={"url": url}).status_code == 403, url


def test_image_proxy_only_serves_species_images(client, monkeypatch):
    import app

    monkeypatch.setattr(app.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no fetch")))
    resp = client.get("/image", query_string={"url": "https://cdn.download.ams.birds.cornell.edu/api/v2/asset/1/320"})
    assert resp.status_code == 200 and resp.mimetype == "image/jpeg"  # placeholder, nothing fetched


def test_api_detections_rate_limit(client, monkeypatch):
    import app

    monkeypatch.setattr(app, "API_RATE_LIMIT", 2)
    monkeypatch.setattr(app.dp, "get_detections_api", lambda params: [])
    headers = {"X-Forwarded-For": "203.0.113.9"}
    codes = [client.get("/api/detections", headers=headers).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
