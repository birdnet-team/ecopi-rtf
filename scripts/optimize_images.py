#!/usr/bin/env python3
"""Generate downscaled copies of header images for responsive delivery.

For every JPEG/PNG in the given directories (default: assets/header_img), writes
responsive/<name>-<width>w.jpg (progressive JPEG) at each target width below the
source width and at the source width itself. Copies newer than their source are
skipped. The app picks them up automatically (utils/images.py) and serves them
via srcset; the original stays as fallback.

Examples:
  python scripts/optimize_images.py
  python scripts/optimize_images.py --force --quality 70
"""

import argparse
import glob
import os

from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIDTHS = (640, 960, 1280)
SOURCE_EXTENSIONS = (".jpg", ".jpeg", ".png")


def variant_path(path, width):
    # Layout must match utils/images.py.
    stem = os.path.splitext(os.path.basename(path))[0]
    return os.path.join(os.path.dirname(path), "responsive", f"{stem}-{width}w.jpg")


def optimize(path, quality, force):
    with Image.open(path) as source:
        icc_profile = source.info.get("icc_profile")
        image = ImageOps.exif_transpose(source).convert("RGB")
    written = []
    for width in [w for w in WIDTHS if w < image.width] + [image.width]:
        out = variant_path(path, width)
        if not force and os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(path):
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if width < image.width:
            resized = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
        else:
            resized = image
        resized.save(out, "JPEG", quality=quality, optimize=True, progressive=True, icc_profile=icc_profile)
        written.append(out)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dirs", nargs="*", default=[os.path.join(ROOT, "assets", "header_img")])
    parser.add_argument("--quality", type=int, default=75, help="JPEG quality (default: 75)")
    parser.add_argument("--force", action="store_true", help="regenerate existing copies")
    args = parser.parse_args()

    for directory in args.dirs:
        for path in sorted(glob.glob(os.path.join(directory, "*"))):
            if not path.lower().endswith(SOURCE_EXTENSIONS):
                continue
            original = os.path.getsize(path) // 1024
            for out in optimize(path, args.quality, args.force):
                print(f"{os.path.getsize(out) // 1024:>5} KB  (original {original} KB)  {os.path.relpath(out, ROOT)}")


if __name__ == "__main__":
    main()
