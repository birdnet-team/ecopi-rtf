import re

import config as cfg
from utils import images


def test_variants_found_for_every_configured_header():
    for filename in cfg.MAIN_HEADER_IMG_LIST + cfg.ABOUT_HEADER_IMG_LIST:
        widths = [width for width, _ in images.variants("header_img", filename)]
        assert widths and widths == sorted(widths) and widths[0] == 640


def test_responsive_image_falls_back_without_variants():
    img = images.responsive_image("header_img", "no_such_image.jpg", "100vw", alt="")
    assert img.src.endswith("/assets/header_img/no_such_image.jpg")
    assert getattr(img, "srcSet", None) is None


def test_responsive_image_srcset():
    filename = cfg.MAIN_HEADER_IMG_LIST[0]
    img = images.responsive_image("header_img", filename, "100vw", className="header-graphic")
    assert img.src.endswith(f"/assets/header_img/{filename}")
    assert img.sizes == "100vw"
    assert re.fullmatch(r"(\S+/responsive/\S+-\d+w\.jpg \d+w)(, \S+/responsive/\S+-\d+w\.jpg \d+w)*", img.srcSet)


def test_rotating_choice_is_stable_within_a_slot():
    options = ["a.jpg", "b.jpg", "c.jpg"]
    slot_start = 1000 * images.ROTATION_SECONDS
    assert images.rotating_choice(options, slot_start) == images.rotating_choice(
        options, slot_start + images.ROTATION_SECONDS - 1
    )
    assert images.rotating_choice(options, slot_start) != images.rotating_choice(
        options, slot_start + images.ROTATION_SECONDS
    )


def test_index_preloads_the_header_the_page_renders(monkeypatch):
    import app
    from pages import about, main

    monkeypatch.setattr(images.time, "time", lambda: 1234567.0)
    client = app.server.test_client()
    expected = images.srcset("header_img", main.header_image())

    home = client.get("/").get_data(as_text=True)
    assert f'imagesrcset="{expected}"' in home and 'fetchpriority="high"' in home
    assert app.HEADER_PRELOAD_MARKER not in home

    # The about header renders without API calls, so check the page side there.
    about_expected = images.srcset("header_img", about.header_image())
    about_html = client.get("/about/de").get_data(as_text=True)
    assert f'imagesrcset="{about_expected}"' in about_html
    assert about.about_page_header("de").children[0].srcSet == about_expected

    detections = client.get("/detections").get_data(as_text=True)
    assert 'rel="preload" as="image"' not in detections
