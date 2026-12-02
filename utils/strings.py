import os
from functools import lru_cache

import yaml

STRINGS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "strings.yaml")


@lru_cache(maxsize=1)
def load_strings() -> dict:
    """Parse strings.yaml once per process (it is read on every page render)."""
    with open(STRINGS_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


class Strings:
    def __init__(self, locale, project=None):
        self.locale = locale
        self.project = project
        self.strings = load_strings()

    def get(self, key):
        if self.project:
            project_strings = self.strings.get("projects", {}).get(self.project, {}).get(key, {})
            value = project_strings.get(self.locale) or project_strings.get("en")
            if value:
                return value
        entry = self.strings.get(key, {})
        return entry.get(self.locale, entry.get("en", ""))
