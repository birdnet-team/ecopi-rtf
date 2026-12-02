#!/usr/bin/env python3
"""Refresh localized species names in assets/<project>_species_info.json from
the BirdNET taxonomy service (https://birdnet.cornell.edu/taxonomy).

Gentle update policy:
  * keys, sci_name, common_name, image, frequencies, blacklisted and
    new_ebird_code are never changed;
  * common_name_<loc> (de, fr, es, it, cs, da) is filled only when it is
    missing/empty or just a copy of the English (or scientific) name;
    genuine existing translations are never overwritten;
  * commonness and taxonomy_sci_name (only if it differs from sci_name) are
    added/updated unless --no-extras is given.

Examples:
  python scripts/update_species_info.py --dry-run
  python scripts/update_species_info.py --project amic --bulk-json /path/taxonomy.json
"""

import argparse
import json
import os
import sys
import tempfile

import requests

BASE_URL = "https://birdnet.cornell.edu/taxonomy"
BULK_URL = BASE_URL + "/api/download/json"
DEFAULT_USER_AGENT = "ecopi-rtf species refresh (ccb-birdnet@cornell.edu)"
DEFAULT_CACHE = os.path.join(os.path.expanduser("~"), ".cache", "ecopi-rtf", "birdnet_taxonomy.json")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
PROJECTS = ("swamp", "amic")
LOCALES = ("de", "fr", "es", "it", "cs")

# Manual mappings for eBird codes that changed / were split in the AviList-based
# taxonomy, or whose eBird code now points to the wrong half of a split.
# value: target eBird code in the taxonomy, or a dict
#   {'code': <target>, 'names': False} to match (commonness etc.) without
#   copying names, e.g. when the target is a lump that is broader than our taxon.
_NA = {
    "yelwar": "yelwar1",  # Yellow Warbler -> American Yellow Warbler (S. aestiva), not manwar1
    "warvir": "eawvir1",  # Warbling Vireo -> Eastern Warbling Vireo
    "hergul": "amhgul1",  # Herring Gull (NA) -> American Herring Gull
    "marwre": "eamwre1",  # Marsh Wren -> Eastern Marsh Wren
    "willet1": "willet2",  # Willet -> Saltmarsh Willet (T. semipalmata)
    "whimbr": "whimbr3",  # Whimbrel (NA) -> Hudsonian Whimbrel
    "comred": "redpol1",  # Common Redpoll -> Redpoll (lumped)
    "hoared": {"code": "redpol1", "names": False},  # Hoary Redpoll -> lumped Redpoll
    "brnowl": "brnowl",  # Barn Owl in NA is American Barn Owl (confirmed)
    "norgos": "norgos",  # NA goshawk -> American Goshawk (confirmed)
}
_EU = {
    "hergul": "euhgul1",  # Herring Gull (EU) -> European Herring Gull
    "comred": "redpol1",  # Common Redpoll -> Redpoll (lumped)
    "lesred1": {"code": "redpol1", "names": False},  # Lesser Redpoll -> lumped Redpoll
    "spofly1": "spofly2",  # Spotted Flycatcher
    "eurnut1": "eurnut3",  # Eurasian Nutcracker -> Northern Nutcracker
    "norgos": "norgos1",  # Eurasian Goshawk (Astur gentilis); 'norgos' is now American Goshawk
    "brnowl": "webowl1",  # Barn Owl in Europe is Western Barn Owl (Tyto alba)
}
OVERRIDES = {"swamp": _NA, "amic": _EU}


def log(msg=""):
    print(msg, flush=True)


# ---------------------------------------------------------------- download
def fetch_bulk(cache_path, user_agent):
    """Download the bulk taxonomy JSON to cache_path, re-using it if the ETag matches."""
    etag_path = cache_path + ".etag"
    headers = {"User-Agent": user_agent}
    if os.path.exists(cache_path) and os.path.exists(etag_path):
        with open(etag_path, encoding="utf-8") as f:
            headers["If-None-Match"] = f.read().strip()
    log(f"Checking {BULK_URL} ...")
    with requests.get(BULK_URL, headers=headers, stream=True, timeout=(15, 600)) as r:
        if r.status_code == 304:
            log(f"Cached taxonomy is current: {cache_path}")
            return cache_path
        r.raise_for_status()
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cache_path), suffix=".part")
        try:
            size = 0
            with os.fdopen(fd, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
                    size += len(chunk)
            os.replace(tmp, cache_path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        log(f"Downloaded {size / 1e6:.1f} MB to {cache_path}")
        etag = r.headers.get("ETag")
        if etag:
            with open(etag_path, "w", encoding="utf-8") as f:
                f.write(etag)
    return cache_path


# ---------------------------------------------------------------- index
class Taxonomy:
    def __init__(self, records):
        self.by_ebird, self.by_ml, self.by_sci, self.by_alias = {}, {}, {}, {}
        self.english_names = set()  # to detect English names used as a fallback
        self.local_names = {}  # (loc, casefolded name) -> records, to flag names of another taxon
        for r in records:
            if r.get("record_type", "species") != "species":
                continue
            for n in (r.get("common_name"), (r.get("common_names") or {}).get("en")):
                if n:
                    self.english_names.add(n.strip().casefold())
            for loc in LOCALES:
                n = (r.get("common_names") or {}).get(loc)
                if n:
                    self.local_names.setdefault((loc, n.strip().casefold()), []).append(r)
            if r.get("ebird_code"):
                self.by_ebird[r["ebird_code"]] = r
            if r.get("ml_taxon_code"):
                self.by_ml.setdefault(r["ml_taxon_code"], r)
            if r.get("scientific_name"):
                self.by_sci.setdefault(r["scientific_name"].lower(), []).append(r)
            for a in r.get("scientific_name_aliases") or []:
                self.by_alias.setdefault(a.lower(), []).append(r)

    def by_sci_name(self, sci):
        """Return (record, how) for an exact or unique-alias scientific name match."""
        if not sci:
            return None, None
        hits = self.by_sci.get(sci.lower(), [])
        if len(hits) == 1:
            return hits[0], "sci_name"
        hits = self.by_alias.get(sci.lower(), [])
        if len(hits) == 1:
            return hits[0], "sci_alias"
        return None, None

    def match(self, project, code, entry):
        """Return (record, how, copy_names)."""
        ov = OVERRIDES.get(project, {}).get(code)
        if ov is not None:
            target, names = (ov["code"], ov.get("names", True)) if isinstance(ov, dict) else (ov, True)
            rec = self.by_ebird.get(target)
            if rec is None:
                log(f"  WARNING: override {code} -> {target} not found in taxonomy")
                return None, None, False
            return rec, "override", names
        for c, how in ((code, "ebird"), (entry.get("new_ebird_code"), "new_ebird_code")):
            if c and c in self.by_ebird:
                return self.by_ebird[c], how, True
        if code in self.by_ml:
            return self.by_ml[code], "ml_taxon_code", True
        rec, how = self.by_sci_name(entry.get("sci_name"))
        return rec, how, rec is not None


# ---------------------------------------------------------------- update
def is_fallback(value, entry, english_names=()):
    """True if value is empty or just the English/scientific name (incl. the
    English name of another taxon, e.g. 'American Barn Owl' as an it name)."""
    if not isinstance(value, str) or not value.strip():
        return True
    v = value.strip().casefold()
    return v in english_names or v in {
        (entry.get("common_name") or "").strip().casefold(),
        (entry.get("sci_name") or "").strip().casefold(),
    }


def cap_first(s):
    # Existing names start upper case (e.g. "Sýkora koňadra"); the service has
    # some lower-case names (cs, sv, ...). Only touch the first character.
    return s[:1].upper() + s[1:] if s else s


def process_project(project, tax, dry_run, extras):
    path = os.path.join(ASSETS_DIR, f"{project}_species_info.json")
    if not os.path.exists(path):
        log(f"== {project}: {path} not found, skipping")
        return
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    data = json.loads(raw)
    ensure_ascii = raw.isascii() and "\\u" in raw
    trailing_nl = raw.endswith("\n")

    filled = {loc: 0 for loc in LOCALES}
    filled_examples = {loc: [] for loc in LOCALES}
    unmatched, sci_matched, conflicts, suspicious, extras_changed = [], [], [], [], 0
    matched = 0

    for code, entry in data.items():
        rec, how, copy_names = tax.match(project, code, entry)
        if rec is None:
            unmatched.append(f"{code} ({entry.get('sci_name')}, {entry.get('common_name')})")
            continue
        matched += 1
        tsci = rec.get("scientific_name") or ""
        if how in ("sci_name", "sci_alias") and not code.startswith("t-"):
            sci_matched.append(f"{code} -> {rec.get('ebird_code')} {tsci} [{how}]")
        if how in ("ebird", "new_ebird_code") and tsci.lower() != (entry.get("sci_name") or "").lower():
            # Stored sci name resolves to a *different* taxon: possible split.
            other, _ = tax.by_sci_name(entry.get("sci_name"))
            if other is not None and other is not rec:
                conflicts.append(
                    f"{code}: stored {entry.get('sci_name')} -> {other.get('ebird_code')} "
                    f"{other.get('common_name')}, but code -> {tsci} {rec.get('common_name')}"
                )

        if copy_names:
            names = rec.get("common_names") or {}
            for loc in LOCALES:
                key = "common_name_" + loc
                new = (names.get(loc) or "").strip()
                cur = entry.get(key)
                if new and isinstance(cur, str) and cur.strip().casefold() != new.casefold():
                    others = [o for o in tax.local_names.get((loc, cur.strip().casefold()), []) if o is not rec]
                    if others and not any(o is rec for o in tax.local_names.get((loc, cur.strip().casefold()), [])):
                        suspicious.append(
                            f'{code} {key}="{cur}" is the name of {others[0].get("scientific_name")}; '
                            f'taxonomy has "{new}" (kept)'
                        )
                if not new or not is_fallback(entry.get(key), entry, tax.english_names) or is_fallback(new, entry):
                    continue
                new = cap_first(new)
                if entry.get(key) != new:
                    entry[key] = new
                    filled[loc] += 1
                    if len(filled_examples[loc]) < 3:
                        filled_examples[loc].append(f"{code}={new}")

        if extras:
            before = (entry.get("commonness"), entry.get("taxonomy_sci_name"))
            if isinstance(rec.get("commonness"), (int, float)):
                entry["commonness"] = float(rec["commonness"])
            if tsci and tsci != entry.get("sci_name"):
                entry["taxonomy_sci_name"] = tsci
            else:
                entry.pop("taxonomy_sci_name", None)
            if (entry.get("commonness"), entry.get("taxonomy_sci_name")) != before:
                extras_changed += 1

    out = json.dumps(data, indent=2, ensure_ascii=ensure_ascii) + ("\n" if trailing_nl else "")
    changed = out != raw

    log(f"== {project} ({os.path.relpath(path, REPO_ROOT)})")
    log(f"  species: {len(data)}  matched: {matched}  unmatched: {len(unmatched)}")
    for u in unmatched:
        log(f"    unmatched: {u}")
    for s in sci_matched:
        log(f"    matched by scientific name (verify): {s}")
    for c in conflicts:
        log(f"    possible split (add to OVERRIDES?): {c}")
    for x in suspicious:
        log(f"    suspicious existing name: {x}")
    log("  names filled: " + ", ".join(f"{loc}={n}" for loc, n in filled.items()))
    for loc in LOCALES:
        if filled_examples[loc]:
            log(f"    {loc}: " + "; ".join(filled_examples[loc]))
    if extras:
        log(f"  entries with commonness/taxonomy_sci_name added or changed: {extras_changed}")
    if not changed:
        log("  no changes")
    elif dry_run:
        log("  dry run: file not written")
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)
        log("  written")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", choices=PROJECTS + ("all",), default="all")
    ap.add_argument("--dry-run", action="store_true", help="report changes without writing files")
    ap.add_argument("--bulk-json", metavar="PATH", help="use a local bulk taxonomy JSON instead of downloading")
    ap.add_argument(
        "--cache", metavar="PATH", default=DEFAULT_CACHE, help=f"download cache path (default: {DEFAULT_CACHE})"
    )
    ap.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    ap.add_argument("--no-extras", action="store_true", help="do not add commonness / taxonomy_sci_name")
    args = ap.parse_args()

    bulk = args.bulk_json or fetch_bulk(args.cache, args.user_agent)
    log(f"Loading {bulk} ...")
    with open(bulk, encoding="utf-8") as f:
        records = json.load(f)
    if isinstance(records, dict):  # tolerate {"species": [...]} style wrappers
        records = next((v for v in records.values() if isinstance(v, list)), [])
    tax = Taxonomy(records)
    log(f"{len(records)} records, {len(tax.by_ebird)} with eBird codes\n")

    for project in PROJECTS if args.project == "all" else (args.project,):
        process_project(project, tax, args.dry_run, not args.no_extras)
        log()
    return 0


if __name__ == "__main__":
    sys.exit(main())
