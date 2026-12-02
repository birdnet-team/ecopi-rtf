"""URL helpers shared by page routing callbacks."""

import config as cfg


def split_path(pathname: str | None) -> tuple[list[str], str | None]:
    """Split a Dash pathname into route parts relative to SITE_ROOT and an optional trailing locale.

    "/swamp/detections/de" -> (["detections"], "de"); "/swamp/" -> ([], None)
    """
    path = (pathname or "/").split("#")[0].split("?")[0]
    if cfg.SITE_ROOT and (path == cfg.SITE_ROOT or path.startswith(cfg.SITE_ROOT + "/")):
        path = path[len(cfg.SITE_ROOT) :]
    parts = [p for p in path.split("/") if p]
    locale = parts.pop() if parts and parts[-1] in cfg.SUPPORTED_SITE_LOCALES.values() else None
    return parts, locale


def route_name(pathname: str | None) -> str:
    """First route segment ("" for the home page), ignoring a trailing locale."""
    parts, _ = split_path(pathname)
    return parts[0] if parts else ""
