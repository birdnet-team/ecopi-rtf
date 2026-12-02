from datetime import datetime

import dash_bootstrap_components as dbc
from dash import dcc, html

import config as cfg
from utils.strings import Strings


def _href(href, locale):
    """Internal links get the current locale before any #fragment: /about#contact -> /about/de#contact."""
    if not href.startswith("/"):
        return href
    path, sep, fragment = href.partition("#")
    return f"{cfg.SITE_ROOT}{path.rstrip('/')}/{locale}{sep}{fragment}"


# Define the footer content
def footer_content(locale):
    strings = Strings(locale, project=cfg.PROJECT_ID)
    footer_columns = []
    for section, links in cfg.FOOTER_LINKS.items():
        footer_columns.append(
            dbc.Col(
                [
                    html.H5(strings.get(section), className="small-text bold-text"),
                    html.Ul(
                        [
                            html.Li(
                                dcc.Link(
                                    strings.get(link["name"]),
                                    href=_href(link["href"], locale),
                                    className="footer-link small-text",
                                    target=link.get("target", "_self"),
                                )
                            )
                            for link in links
                        ],
                        className="list-unstyled",
                    ),
                ],
                width=6,
                md=3,
                lg=2,
                className="mb-4 text-left",
            )
        )

    footer_bottom_logos = []
    num_logos = len(cfg.FOOTER_BOTTOM_LOGOS)
    for logo in cfg.FOOTER_BOTTOM_LOGOS:
        footer_bottom_logos.append(
            dbc.Col(
                html.Div(
                    html.Img(src=cfg.SITE_ROOT + f"/assets/logo_img/{logo}", alt="", className="footer-logo"),
                    className="footer-logo-container",
                ),
                width=12,
                md=6,
                lg=max(4, int(12 / num_logos)),
                className="text-center",
            )
        )

    return html.Footer(
        [
            html.Div(
                html.Img(src=cfg.SITE_ROOT + f"/assets/logo_img/{cfg.FOOTER_TOP_LOGO}", alt="", className="footer-logo")
            ),
            dbc.Container(
                dbc.Row(footer_columns, className="justify-content-center"),
                fluid=True,
                className="footer-content",
            ),
            dbc.Container(
                dbc.Row(footer_bottom_logos, className="justify-content-center"),
                fluid=True,
                className="footer-bottom-logos",
            ),
            html.P(
                f"© {datetime.now().strftime('%Y')} {cfg.COPYRIGHT_HOLDERS}" if len(cfg.COPYRIGHT_HOLDERS) > 0 else ""
            ),
        ],
        className="footer",
    )
