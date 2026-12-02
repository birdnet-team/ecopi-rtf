import pytest

import config as cfg
from utils.routing import route_name, split_path


@pytest.mark.parametrize(
    ("site_root", "pathname", "expected"),
    [
        ("", "/", ([], None)),
        ("", "/en", ([], "en")),
        ("", "/detections/fr", (["detections"], "fr")),
        ("", "/recorder/3/de", (["recorder", "3"], "de")),
        ("/swamp", "/swamp/", ([], None)),
        ("/swamp", "/swamp/de", ([], "de")),
        ("/swamp", "/swamp/about#about-contact", (["about"], None)),
        ("/swamp", "/swamp/species/bkcchi", (["species", "bkcchi"], None)),
    ],
)
def test_split_path(monkeypatch, site_root, pathname, expected):
    monkeypatch.setattr(cfg, "SITE_ROOT", site_root)
    assert split_path(pathname) == expected


def test_route_name(monkeypatch):
    monkeypatch.setattr(cfg, "SITE_ROOT", "/amic")
    assert route_name("/amic/detections/en") == "detections"
    assert route_name("/amic/") == ""
