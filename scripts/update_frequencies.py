#!/usr/bin/env python3
"""Replace the weekly ``frequencies`` in ``assets/<project>_species_info.json`` with
BirdNET Geomodel v4.0 predictions at each project's deployment location.

The geomodel (https://github.com/birdnet-team/geomodel) takes (latitude, longitude,
week 1-48) and returns one score per species (0-1, in label order). A score of 0.1
corresponds to a species reported on about 0.3 % of eBird checklists. The app expects
values on a 0-100 scale (see ``utils.data_processor.get_confidence_score``: >= 10 is
common, 0-10 rare, 0 absent), so the script stores ``score * 100`` rounded to three
decimals. Weeks run 1-48, four per month, which matches the app's indexing
(``frequencies[week - 1]``).

Species are matched by scientific name (``sci_name``, then ``taxonomy_sci_name``),
with a small alias table for known renames. Unmatched species keep their existing
frequencies and are reported. Nothing else in the files changes; the existing JSON
formatting (indent, ensure_ascii, trailing newline) is preserved.

Usage:
    pip install -r scripts/requirements-scripts.txt
    python scripts/update_frequencies.py --project all --dry-run
    python scripts/update_frequencies.py --project all                    # in place
    python scripts/update_frequencies.py --project swamp --output-dir /tmp/out
    python scripts/update_frequencies.py --project amic --model path/to/model.onnx
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ("swamp", "amic")

RELEASE_API = "https://api.github.com/repos/birdnet-team/geomodel/releases/tags/{tag}"
DEFAULT_TAG = "v4.0"
VARIANT_SUFFIX = {"fp32": "_FP32.onnx", "fp16": "_FP16.onnx", "int8": "_INT8.onnx"}
DEFAULT_CACHE = Path("~/.cache/ecopi-rtf/geomodel").expanduser()

N_WEEKS = 48

# Species code -> geomodel scientific name. For names that still exist in the
# geomodel taxonomy but now mean a different (split) species.
CODE_ALIASES = {
    "yelwar": "Setophaga aestiva",  # Yellow Warbler (N. America); S. petechia is now Mangrove Warbler
}

# Old scientific name -> geomodel scientific name, used when the old name is not in the labels.
SCI_ALIASES = {
    "Accipiter cooperii": "Astur cooperii",
    "Accipiter gentilis": "Astur gentilis",
    "Accipiter atricapillus": "Astur atricapillus",
    "Dryobates villosus": "Leuconotopicus villosus",
    "Corvus monedula": "Coloeus monedula",
    "Dendrocopos minor": "Dryobates minor",
    "Troglodytes hiemalis": "Nannus hiemalis",
    "Troglodytes troglodytes": "Nannus troglodytes",
    "Coccothraustes vespertinus": "Hesperiphona vespertina",
    "Ixobrychus exilis": "Botaurus exilis",
    "Ixobrychus minutus": "Botaurus minutus",
    "Acanthis hornemanni": "Acanthis flammea",  # lumped into Redpoll
    "Acanthis cabaret": "Acanthis flammea",  # lumped into Redpoll
    "Emberiza schoeniclus": "Schoeniclus schoeniclus",
    "Charadrius dubius": "Thinornis dubius",
}


# --------------------------------------------------------------------------- model


def _download(url: str, dest: Path) -> None:
    import requests

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    print(f"  downloading {url}", file=sys.stderr)
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_release(cache_dir: Path, tag: str, variant: str) -> tuple[Path, Path]:
    """Download (if not cached) the ONNX export and label file of a geomodel release."""
    import requests

    cache_dir = cache_dir / tag
    r = requests.get(RELEASE_API.format(tag=tag), timeout=30, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    assets = {a["name"]: a["browser_download_url"] for a in r.json().get("assets", [])}

    model_name = next((n for n in assets if n.endswith(VARIANT_SUFFIX[variant])), None)
    labels_name = next((n for n in assets if n.lower().endswith("_labels.txt")), None)
    if model_name is None or labels_name is None:
        sys.exit(f"release {tag}: no {VARIANT_SUFFIX[variant]} or label file among {sorted(assets)}")

    sums = {}
    if "SHA256SUMS.txt" in assets:
        sums_path = cache_dir / "SHA256SUMS.txt"
        if not sums_path.exists():
            _download(assets["SHA256SUMS.txt"], sums_path)
        for line in sums_path.read_text().splitlines():
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0].lower()

    paths = []
    for name in (model_name, labels_name):
        path = cache_dir / name
        if not path.exists() or (name in sums and _sha256(path) != sums[name]):
            _download(assets[name], path)
        if name in sums and _sha256(path) != sums[name]:
            path.unlink()
            sys.exit(f"checksum mismatch for {name}")
        paths.append(path)
    return paths[0], paths[1]


def find_labels(model: Path) -> Path | None:
    """Label file next to a model: <stem>_Labels.txt, the same without _FP32/_INT8/_FP16, or labels.txt."""
    stems = [model.stem]
    for suffix in ("_FP32", "_FP16", "_INT8"):
        if model.stem.endswith(suffix):
            stems.append(model.stem[: -len(suffix)])
    for stem in stems:
        for tail in ("_Labels.txt", "_labels.txt"):
            if (model.parent / (stem + tail)).exists():
                return model.parent / (stem + tail)
    return model.parent / "labels.txt" if (model.parent / "labels.txt").exists() else None


def read_labels(path: Path) -> list[tuple[str, str, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = line.split("\t")
            rows.append((r[0], r[1] if len(r) > 1 else "", r[2] if len(r) > 2 else ""))
    return rows


class Geomodel:
    def __init__(self, model_path: Path, labels_path: Path):
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.labels = read_labels(labels_path)
        self.index: dict[str, int] = {}
        for i, (_, sci, _) in enumerate(self.labels):
            self.index.setdefault(sci.strip().lower(), i)

    def weekly_scores(self, lat: float, lon: float) -> np.ndarray:
        """[48, n_species] scores for weeks 1..48 at one place."""
        x = np.array([[lat, lon, w] for w in range(1, N_WEEKS + 1)], np.float32)
        scores = self.session.run(None, {self.input_name: x})[0]
        if scores.shape[1] != len(self.labels):
            sys.exit(f"model has {scores.shape[1]} outputs but the label file {len(self.labels)} rows")
        return scores

    def lookup(self, name: str | None) -> int | None:
        return self.index.get(name.strip().lower()) if name else None


# --------------------------------------------------------------------------- species files


def load_project(project: str) -> tuple[float, float, Path]:
    cfg = yaml.safe_load((REPO_ROOT / "configs" / f"{project}_config.yaml").read_text(encoding="utf-8"))
    species_file = REPO_ROOT / "assets" / f"{cfg['SPECIES_DATA']}_species_info.json"
    return float(cfg["DEPLOYMENT_LAT"]), float(cfg["DEPLOYMENT_LON"]), species_file


def json_style(raw: str) -> dict:
    """Indent, ensure_ascii and trailing newline of an existing JSON file."""
    lines = raw.splitlines()
    indent = None
    if len(lines) > 1:
        stripped = lines[1].lstrip(" ")
        indent = len(lines[1]) - len(stripped) or None
    has_non_ascii = any(ord(c) > 127 for c in raw)
    return {"indent": indent, "ensure_ascii": not has_non_ascii and "\\u" in raw, "newline": raw.endswith("\n")}


def match(model: Geomodel, code: str, entry: dict) -> tuple[int | None, str | None]:
    """Label index and the name it matched under."""
    candidates = [CODE_ALIASES.get(code), entry.get("sci_name"), entry.get("taxonomy_sci_name")]
    for name in candidates:
        idx = model.lookup(name)
        if idx is not None:
            return idx, name
    for name in (entry.get("sci_name"), entry.get("taxonomy_sci_name")):
        alias = SCI_ALIASES.get((name or "").strip())
        idx = model.lookup(alias)
        if idx is not None:
            return idx, alias
    return None, None


def update_project(project: str, model: Geomodel, output_dir: Path | None, dry_run: bool, show: list[str]) -> dict:
    lat, lon, species_file = load_project(project)
    raw = species_file.read_text(encoding="utf-8")
    style = json_style(raw)
    data = json.loads(raw)
    scores = model.weekly_scores(lat, lon)  # [48, n_species]

    matched, unmatched, renamed = 0, [], []
    for code, entry in data.items():
        if "frequencies" not in entry:
            continue
        idx, name = match(model, code, entry)
        if idx is None:
            unmatched.append(f"{code} ({entry.get('sci_name')}, {entry.get('common_name')})")
            continue
        if name != entry.get("sci_name"):
            renamed.append(f"{code}: {entry.get('sci_name')} -> {name}")
        old = entry["frequencies"]
        entry["frequencies"] = [round(float(s) * 100, 3) for s in scores[:, idx]]
        matched += 1
        if code in show:
            print(f"  {code:10s} old: {' '.join(f'{v:5.1f}' for v in old)}")
            print(f"  {'':10s} new: {' '.join(f'{v:5.1f}' for v in entry['frequencies'])}")

    out = json.dumps(data, indent=style["indent"], ensure_ascii=style["ensure_ascii"])
    if style["newline"]:
        out += "\n"
    target = (output_dir / species_file.name) if output_dir else species_file

    print(
        f"{project}: {lat}, {lon} -> {species_file.relative_to(REPO_ROOT)}: "
        f"{matched} matched, {len(unmatched)} unmatched"
    )
    for r in renamed:
        print(f"  name   {r}")
    for u in unmatched:
        print(f"  kept   {u}")

    if dry_run:
        print(f"  dry run: would write {target}")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(out)
        os.replace(tmp, target)
        print(f"  wrote {target}")
    return {"matched": matched, "unmatched": unmatched}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--project", choices=PROJECTS + ("all",), default="all")
    p.add_argument("--model", type=Path, help="geomodel ONNX file (default: download the release export)")
    p.add_argument("--labels", type=Path, help="label file for --model (default: found next to the model)")
    p.add_argument(
        "--variant", choices=sorted(VARIANT_SUFFIX), default="fp32", help="ONNX export to download (default: fp32)"
    )
    p.add_argument("--tag", default=DEFAULT_TAG, help=f"geomodel release tag (default: {DEFAULT_TAG})")
    p.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    p.add_argument("--output-dir", type=Path, help="write updated JSON files here instead of in place")
    p.add_argument("--dry-run", action="store_true", help="report matches without writing")
    p.add_argument(
        "--show", nargs="*", default=[], metavar="CODE", help="print old and new weekly values for these species codes"
    )
    args = p.parse_args(argv)

    if args.model:
        labels = args.labels or find_labels(args.model)
        if labels is None:
            p.error(f"no label file next to {args.model}; pass --labels")
        model_path = args.model
    else:
        model_path, labels = fetch_release(args.cache_dir.expanduser(), args.tag, args.variant)
    print(f"model:  {model_path}\nlabels: {labels}")
    model = Geomodel(model_path, labels)

    projects = PROJECTS if args.project == "all" else (args.project,)
    for project in projects:
        update_project(project, model, args.output_dir, args.dry_run, args.show)


if __name__ == "__main__":
    main()
