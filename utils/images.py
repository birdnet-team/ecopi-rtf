"""Responsive images: downscaled copies made by scripts/optimize_images.py, served via srcset."""

import glob
import os
import re
import time
from functools import cache
from html import escape

from dash import html

import config as cfg

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
VARIANT_DIR = "responsive"

# Header images rotate per time slot rather than per request, so the preload in the
# index HTML and the page callback (a separate request) pick the same image.
ROTATION_SECONDS = 600


@cache
def variants(subdir: str, filename: str) -> tuple[tuple[int, str], ...]:
    """(width, path below assets/) of the copies of assets/<subdir>/<filename>, narrowest first."""
    stem = os.path.splitext(filename)[0]
    pattern = re.compile(re.escape(stem) + r"-(\d+)w\.jpg")
    found = []
    for path in glob.glob(os.path.join(ASSETS_DIR, subdir, VARIANT_DIR, glob.escape(stem) + "-*w.jpg")):
        match = pattern.fullmatch(os.path.basename(path))
        if match:
            found.append((int(match[1]), f"{subdir}/{VARIANT_DIR}/{match[0]}"))
    return tuple(sorted(found))


def srcset(subdir: str, filename: str) -> str:
    return ", ".join(f"{cfg.SITE_ROOT}/assets/{path} {width}w" for width, path in variants(subdir, filename))


def rotating_choice(options: list[str], now: float | None = None) -> str:
    slot = int((time.time() if now is None else now) // ROTATION_SECONDS)
    return options[slot % len(options)]


def responsive_image(subdir: str, filename: str, sizes: str, **img_props):
    """<img> with a srcset of the downscaled copies; the original stays as src."""
    src = f"{cfg.SITE_ROOT}/assets/{subdir}/{filename}"
    candidates = srcset(subdir, filename)
    if not candidates:
        return html.Img(src=src, **img_props)
    return html.Img(src=src, srcSet=candidates, sizes=sizes, **img_props)


def preload_link(subdir: str, filename: str, sizes: str) -> str:
    """<link rel=preload> for the index HTML, so the image loads alongside the JS bundles."""
    candidates = srcset(subdir, filename)
    if not candidates:
        return f'<link rel="preload" as="image" href="{escape(f"{cfg.SITE_ROOT}/assets/{subdir}/{filename}")}" fetchpriority="high">'
    return (
        f'<link rel="preload" as="image" imagesrcset="{escape(candidates)}" '
        f'imagesizes="{escape(sizes)}" fetchpriority="high">'
    )
