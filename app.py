import json
import logging
import os
import re
import threading
import time
from functools import lru_cache
from urllib.parse import urlparse

import dash
import diskcache
import requests
from dash import dcc, html
from dash.dependencies import ALL, Input, Output, State
from flask import Response, jsonify, request, send_file
from flask_cors import CORS

import config as cfg
from pages import about as about_page
from pages import main as main_page
from pages.about import about_page_content
from pages.dashboard import dashboard_page_content
from pages.detections import detections_page_content, register_detections_callbacks
from pages.main import main_page_content, register_main_callbacks
from pages.privacy import privacy_page_content
from pages.recorder import display_recorder_page, register_recorder_callbacks
from pages.species import display_species_page, register_species_callbacks
from utils import data_processor as dp
from utils import images
from utils.cache import get_cache
from utils.routing import route_name, split_path
from utils.stats import increment_site_views
from utils.strings import Strings
from widgets.footer import footer_content
from widgets.nav_bar import nav_bar
from widgets.recent_detections import register_recent_detections_callbacks

log = logging.getLogger(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Initialize Dash app
app = dash.Dash(
    __name__,
    external_stylesheets=[
        # dbc.themes.BOOTSTRAP,
    ],
    # d3 is only needed by the livestream player
    external_scripts=[f"{cfg.SITE_ROOT}/assets/external/{f}" for f in ("d3.v6.min.js", "d3-scale-chromatic.v1.min.js")]
    if cfg.LIVE_STREAM_URL
    else [],
    assets_ignore=r".*\.esm\.js|.*d3.*\.js|service-worker\.js",
    suppress_callback_exceptions=True,
    title=cfg.PAGE_TITLE,
    update_title=None,
    requests_pathname_prefix="/" if cfg.SITE_ROOT == "" else cfg.SITE_ROOT + "/",
)

# Enable CORS
CORS(app.server)

HEADER_PRELOAD_MARKER = "<!-- header-preload -->"

# Define custom index string to include custom favicon and CSS
app.index_string = f"""
<!DOCTYPE html>
<html>
    <head>
        {{%metas%}}
        <title>{{%title%}}</title>
        {HEADER_PRELOAD_MARKER}
        <link rel="icon" type="image/x-icon" href="{cfg.SITE_ROOT}/assets/{cfg.FAVICON}">
        <link rel="manifest" href="{cfg.SITE_ROOT}/{cfg.PWA_MANIFEST}">
        {{%css%}}

    </head>
    <body>
        {{%app_entry%}}
        <footer>
            {{%config%}}
            {{%scripts%}}
            {{%renderer%}}
        </footer>
        <script>
            if ('serviceWorker' in navigator) {{
                navigator.serviceWorker.register("{cfg.SITE_ROOT}/service-worker.js", {{scope: "{cfg.SITE_ROOT}/"}})
                .then(function(registration) {{
                    console.log('Service Worker registered with scope:', registration.scope);
                }}).catch(function(error) {{
                    console.log('Service Worker registration failed:', error);
                }});
            }}
        </script>
    </body>
</html>
"""


@dash.hooks.index()
def add_header_preload(index):
    """Preload the header image: Dash renders pages client-side, so the browser would
    otherwise discover it only after all JS bundles and the page callback have loaded."""
    parts, _ = split_path(request.path)
    if not parts:
        tag = images.preload_link("header_img", main_page.header_image(), main_page.HEADER_SIZES)
    elif parts == ["about"]:
        tag = images.preload_link("header_img", about_page.header_image(), about_page.HEADER_SIZES)
    else:
        tag = ""
    return index.replace(HEADER_PRELOAD_MARKER, tag, 1)


# Function to determine the locale from the user agent
def get_locale_from_user_agent():
    supported_locales = cfg.SUPPORTED_SITE_LOCALES.values()
    accept_language = request.headers.get("Accept-Language", "")
    for lang in accept_language.split(","):
        lang_code = lang.split(";")[0].strip()
        if lang_code in supported_locales:
            return lang_code
        if lang_code.split("-")[0] in supported_locales:
            return lang_code.split("-")[0]
    return cfg.DEFAULT_SITE_LOCALE


# Define overall layout
def app_layout(initial_locale):
    if initial_locale is None:
        initial_locale = cfg.DEFAULT_SITE_LOCALE
    return html.Div(
        [
            dcc.Location(id="url", refresh=False),  # Track the URL
            dcc.Store(id="audio-store"),  # Store for audio URLs
            dcc.Store(id="play-audio-store"),  # Store for the audio to be played
            dcc.Store(id="species-stats-store"),  # Store for species stats
            dcc.Store(id="species-data-store"),  # Store for species data
            dcc.Store(id="recorder-stats-store"),  # Store for recorder stats
            dcc.Store(id="recorder-data-store"),  # Store for recorder data
            dcc.Store(id="locale-store", data=initial_locale),  # Store for selected locale
            html.Div(id="dummy-output"),  # Dummy output for page reload
            html.Div(id="dynamic-layout"),  # Dynamic layout based on locale
        ]
    )


# Callback to update the dynamic layout based on the locale
@app.callback(Output("dynamic-layout", "children"), [Input("locale-store", "data")])
def update_layout(locale):
    if locale is None:
        locale = cfg.DEFAULT_SITE_LOCALE
    return html.Div(
        [
            # Header Section with Logo and Navigation Bar
            nav_bar(locale),
            # Content will be rendered here based on the URL
            html.Div(id="page-content"),
            # Footer Section
            footer_content(locale),
        ]
    )


# Callback to toggle the collapse on small screens
@app.callback(
    Output("navbar-collapse", "is_open"),
    [
        Input("navbar-toggler", "n_clicks"),
        Input("nav-logo-short", "n_clicks"),
        Input("nav-logo-long", "n_clicks"),
        Input("nav-home", "n_clicks"),
        Input("nav-dashboard", "n_clicks"),
        Input("nav-detections", "n_clicks"),
        Input("nav-about", "n_clicks"),
        Input("nav-donate", "n_clicks"),
        Input({"type": "nav-recorder", "index": ALL}, "n_clicks"),
        Input({"type": "nav-locale", "index": ALL}, "n_clicks"),
    ],
    [State("navbar-collapse", "is_open")],
)
def toggle_navbar_collapse(
    n_toggler,
    n_logo_short,
    n_logo_long,
    n_home,
    n_dashboard,
    n_detections,
    n_about,
    n_donate,
    n_recorders,
    n_locales,
    is_open,
):
    ctx = dash.callback_context
    if not ctx.triggered:
        return is_open
    else:
        button_id = ctx.triggered[0]["prop_id"].split(".")[0]
        if button_id == "navbar-toggler":
            return not is_open
        else:
            return False


# Callback to update the active nav link based on the URL
@app.callback(
    [
        Output("nav-home", "className"),
        Output("nav-dashboard", "className"),
        Output("nav-detections", "className"),
        Output("nav-about", "className"),
    ],
    [Input("url", "pathname")],
)
def update_active_nav(pathname):
    route = route_name(pathname)
    return tuple("nav-link active-nav" if route == r else "nav-link" for r in ("", "dashboard", "detections", "about"))


# Callback to update the page content based on the URL
@app.callback(Output("page-content", "children"), [Input("url", "pathname"), Input("locale-store", "data")])
def display_page(pathname, locale):
    headers = request.headers
    parts, path_locale = split_path(pathname)
    locale = path_locale or locale
    route = parts[0] if parts else ""
    arg = parts[1] if len(parts) == 2 else None

    try:
        if not parts:
            increment_site_views("main page", headers)
            return main_page_content(locale)
        elif parts == ["dashboard"]:
            increment_site_views("dashboard", headers)
            return dashboard_page_content(locale)
        elif route == "recorder" and arg:
            increment_site_views(f"recorder {arg}", headers)
            return display_recorder_page(arg, locale)
        elif route == "species" and arg:
            increment_site_views(f"species {arg}", headers)
            return display_species_page(arg, locale)
        elif parts == ["detections"]:
            increment_site_views("detections", headers)
            return detections_page_content(locale)
        elif parts == ["about"]:
            increment_site_views("about", headers)
            return about_page_content(locale)
        elif parts == ["privacy"]:
            increment_site_views("privacy", headers)
            return privacy_page_content(locale)
        else:
            log.info("404 Page Not Found: %s", pathname)
            return _message_page("404", "Page not found.", locale)
    except Exception:
        log.exception("Error resolving page %s", pathname)
        return _message_page("Oops", "An error occurred while trying to display the page. Please try again.", locale)


def _message_page(title, text, locale):
    return html.Div(
        [
            html.H3(title, className="mt-5"),
            html.P(text),
            html.A(
                Strings(locale).get("widget_footer_site_links_home") or "Home",
                href=cfg.SITE_ROOT + "/",
                className="btn btn-href",
            ),
        ],
        className="main-content text-center",
        style={"minHeight": "50vh"},
    )


# Callback to update the site locale based on the selected language
@app.callback(
    Output("locale-store", "data"),
    [Input({"type": "nav-locale", "index": ALL}, "n_clicks"), Input("url", "pathname")],
    [State("locale-store", "data")],
)
def update_locale(n_clicks, pathname, current_locale):
    ctx = dash.callback_context
    _, path_locale = split_path(pathname)
    if path_locale:
        return path_locale

    if not ctx.triggered:
        return current_locale
    else:
        try:
            locale = json.loads(ctx.triggered[0]["prop_id"].split(".")[0])["index"]
        except (json.JSONDecodeError, KeyError):
            return current_locale
        if locale != current_locale:
            return locale
        return current_locale


# Callback to reload the page when the locale is updated
@app.callback(Output("dummy-output", "children"), [Input("locale-store", "data")], [State("url", "href")])
def reload_page(locale, href):
    if locale and href:
        return dcc.Location(href=href, id="dummy-location")
    return ""


# Home page route
@app.server.route("/")
def serve_layout():
    initial_locale = get_locale_from_user_agent()
    return app_layout(initial_locale)


# Ping route
@app.server.route("/ping")
def ping():
    return jsonify(status="ok" if dp.ping() else "error")


def _api_response(fn):
    try:
        return jsonify(fn(request.args.to_dict()))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception:
        log.exception("API request failed")
        return jsonify(error="internal error"), 500


# API route /detections (bounded: see /api/help)
# Example usage: /api/detections?species=amecro,blujay&recorder_id=1,2,3&min_conf=0.5&from_date=2025-01-01&to_date=2025-01-31&limit=100&has_media=true
API_RATE_LIMIT = 30  # /api/detections requests per client and minute


def _rate_limited() -> bool:
    client = (request.headers.get("X-Forwarded-For") or request.remote_addr or "?").split(",")[0].strip()
    key = f"ratelimit:{client}:{int(time.time() // 60)}"
    store = get_cache()
    count = store.incr(key, default=0)
    if count == 1:
        store.touch(key, expire=120)
    return count > API_RATE_LIMIT


@app.server.route("/api/detections")
def api_detections():
    if _rate_limited():
        return jsonify(error="rate limit exceeded, please slow down"), 429
    return _api_response(dp.get_detections_api)


# API route /species metadata
# Example usage: /api/species?species=amecro,blujay&locale=en
@app.server.route("/api/species")
def api_species():
    return _api_response(dp.get_species_data_api)


# API route /recorders metadata
@app.server.route("/api/recorders")
def api_recorders():
    return _api_response(dp.get_recorders_data_api)


# API help route (summarizes the interface and parameters)
@app.server.route("/api/help")
def api_help():
    help_info = {
        "/api/detections": {
            "description": "Retrieve detection data with optional filters.",
            "parameters": {
                "species": "Comma-separated list of species codes (e.g., amecro,blujay). Leave empty for all.",
                "recorder_id": "Comma-separated list of recorder IDs (e.g., 1,2,3). Leave empty for all.",
                "min_conf": "Minimum confidence threshold (e.g., 0.85). Default is 0.5.",
                "from_date": "Start (ISO 8601, e.g., 2025-01-01), rounded to the hour. Default: last 24 h. Max window: 31 days (366 for sum=day/week/month).",
                "to_date": "End (ISO 8601, e.g., 2025-01-31), rounded up to the hour. Default: now.",
                "limit": "Maximum number of records to return (default 100, max 1000).",
                "has_media": "Filter for detections with media (true/false). Leave empty for no filter.",
                "sum": "Return counts per interval instead of detections: hour (hour of day), day, week or month.",
            },
            "example": "/api/detections?species=amecro,blujay&recorder_id=1,2&min_conf=0.5&from_date=2025-01-01&to_date=2025-01-31&limit=100&has_media=true",
        },
        "/api/species": {
            "description": "Retrieve species metadata.",
            "parameters": {
                "species": "Comma-separated list of species codes (e.g., amecro,blujay). Leave empty for all.",
                "locale": "Locale code for localization (e.g., en, es). Default is 'en'.",
            },
            "example": "/api/species?species=amecro,blujay&locale=en",
        },
        "/api/recorders": {
            "description": "Retrieve recorder metadata.",
            "parameters": {
                "recorder_id": "Comma-separated list of recorder IDs (e.g., 1,2,3). Leave empty for all.",
                "locale": "Locale code for localization (e.g., en, es). Default is 'en'.",
            },
            "example": "/api/recorders?recorder_id=1,2&locale=en",
        },
    }
    return jsonify(help_info)


@app.server.route("/service-worker.js")
def service_worker():
    # Served from the site root so its scope covers the pages, not only /assets/
    return send_file(
        os.path.join(BASE_DIR, "assets", "service-worker.js"), mimetype="application/javascript", max_age=0
    )


@lru_cache(maxsize=1)
def _custom_css():
    colors = f"""
    :root {{
        --primary-color: {cfg.PRIMARY_COLOR};
        --secondary-color: {cfg.SECONDARY_COLOR};
        --button-color: {cfg.BUTTON_COLOR};
        --plot-primary-color: {cfg.PLOT_PRIMARY_COLOR};
    }}
    """
    with open(os.path.join(BASE_DIR, "assets", "style", "custom.css"), encoding="utf-8") as f:
        return colors + f.read().replace("{{SITE_ROOT}}", cfg.SITE_ROOT)


@lru_cache(maxsize=1)
def _popup_js():
    with open(os.path.join(BASE_DIR, "assets", "js", "popup.mjs"), encoding="utf-8") as f:
        return f.read().replace("{{SITE_ROOT}}", cfg.SITE_ROOT)


@app.server.route("/assets/style/custom.css")
def custom_css():
    return Response(_custom_css(), mimetype="text/css", headers={"Cache-Control": "public, max-age=3600"})


@app.server.route("/assets/js/popup.mjs")
def popup_js():
    return Response(_popup_js(), mimetype="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


# ---------------------------------------------------------------- proxies
# Only fetch known resources (no open proxy / SSRF), never forward credentials, no redirects.
_proxy_store = diskcache.Cache(
    os.path.join(os.path.dirname(cfg.CACHE_DIR), "proxy"), size_limit=2 * 1024**3, eviction_policy="least-recently-used"
)
TILE_HOSTS = (
    "tile.openstreetmap.org",
    "a.tile.openstreetmap.org",
    "b.tile.openstreetmap.org",
    "c.tile.openstreetmap.org",
)
TILE_PATH = re.compile(r"^/(\d{1,2})/\d{1,7}/\d{1,7}\.png$")
MEDIA_UID = re.compile(r"/detections/media/([0-9a-fA-F-]{36})/?$")
PROXY_HEADERS = {"User-Agent": "ecopi-rtf/2.0 (+https://github.com/birdnet-team/ecopi-rtf)"}
DUMMY_SPECIES_IMG = os.path.join(BASE_DIR, "assets", "species_img", "dummy_species.jpg")
# Species images: exactly the remote images referenced in the species info (plus the size variants we request)
SPECIES_IMAGES = {
    f"{src}{suffix}"
    for src in (info.get("image", {}).get("src", "") for info in cfg.SPECIES_DATA.values())
    if src.startswith("https://")
    for suffix in ("", "/160", "/320", "/900")
}


def _cached_fetch(url, mimetype, max_bytes=10 * 1024**2):
    """Serve ``url`` from the size-bounded proxy cache, fetching it once if needed. None on failure."""
    content = _proxy_store.get(url)
    if content is None:
        try:
            resp = requests.get(url, headers=PROXY_HEADERS, timeout=15, allow_redirects=False)
        except requests.RequestException:
            return None
        if resp.status_code != 200 or len(resp.content) > max_bytes:
            return None
        content = resp.content
        _proxy_store.set(url, content)
    return Response(content, mimetype=mimetype, headers={"Cache-Control": "public, max-age=604800"})


def _https_host(url):
    parsed = urlparse(url or "")
    return parsed.hostname if parsed.scheme == "https" else None


@app.server.route("/image")
def proxy_image():
    url = request.args.get("url", "")
    if url in SPECIES_IMAGES:
        response = _cached_fetch(url, "image/jpeg")
        if response is not None:
            return response
    return send_file(DUMMY_SPECIES_IMG, mimetype="image/jpeg")


@app.server.route("/tile")
def proxy_tile():
    parsed = urlparse(request.args.get("url", ""))
    match = TILE_PATH.match(parsed.path)
    if _https_host(parsed.geturl()) not in TILE_HOSTS or not match or parsed.query or int(match.group(1)) > 19:
        return "Tile not allowed", 403
    url = f"https://tile.openstreetmap.org{parsed.path}"
    return _cached_fetch(url, "image/png") or ("Failed to fetch tile", 502)


# Audio snippets are public on api.ecopi.de; the proxy only avoids CORS issues in the player.
@app.server.route("/media")
def proxy_media():
    url = request.args.get("url", "")
    match = MEDIA_UID.search(urlparse(url).path) if _https_host(url) in ("api.ecopi.de", "owl.ecopi.de") else None
    if not match:
        return "Media source not allowed", 403
    media_url = f"https://api.ecopi.de/api/v0.2/detections/media/{match.group(1).lower()}/"
    return _cached_fetch(media_url, "audio/mpeg") or ("Failed to fetch media", 502)


# Warm the data cache (call every 5 minutes, e.g. from cron; lock-protected and rate-limited)
@app.server.route("/cache")
def cache():
    threading.Thread(target=dp.warm_cache, daemon=True).start()
    return jsonify(status="started")


# PWA manifest
cfg.make_pwa_manifest(cfg.PWA_MANIFEST, locale=cfg.DEFAULT_SITE_LOCALE)

# Layout of the Dash app
app.layout = serve_layout

# Register callbacks
register_main_callbacks(app)
register_recent_detections_callbacks(app)
register_species_callbacks(app)
register_recorder_callbacks(app)
register_detections_callbacks(app)

# App server
server = app.server

# Run the app on the local server
if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=cfg.PORT)
