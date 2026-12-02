import json

import dash_bootstrap_components as dbc
from dash import dcc, html
from dash.dependencies import MATCH, Input, Output, State

import config as cfg
from utils import data_processor as dp
from utils.strings import Strings


def recent_detections(num_cards=8, hours=7 * 24, locale="en"):
    strings = Strings(locale, project=cfg.PROJECT_ID)
    last_detections = dp.get_last_n_detections(n=max(12, num_cards), hours=hours, min_count=5, locale=locale)
    if len(last_detections) < 4:
        last_detections = dp.get_last_n_detections(n=max(12, num_cards), hours=hours, min_count=1, locale=locale)

    show_more = True if len(last_detections) >= 4 and num_cards <= 12 else False
    cards = []
    datalist = []

    for idx, (species, data) in enumerate(last_detections.items()):
        data["datetime"] = f"{strings.get('recorder_table_header_date')}: {data['datetime']}"
        data["recorder_field_id"] = f"{strings.get('species_table_header_recorder')}: #{data['recorder_field_id']}"
        data["share_data"] = dp.get_share_data(data, locale)
        data["share_error"] = strings.get("misc_share_error")
        data["score_text"] = dp.format_decimal(data["confidence"] / 10.0, locale)
        datalist.append(data)
        card = dbc.Col(
            dbc.Card(
                [
                    html.Div(
                        [
                            dcc.Link(
                                dbc.CardImg(
                                    src=data["image_url"], alt=data["common_name"], top=True, className="card-img-top"
                                ),
                                href=f"{cfg.SITE_ROOT}/species/{species}",
                            ),
                            html.Div(
                                html.Div(
                                    [html.I(className="bi bi-play-circle-fill", id=f"play-icon-{idx}")],
                                    id={"type": "recent-detections-play-icon", "index": idx},
                                    role="button",
                                    title=f"{strings.get('misc_play_recording')}: {data['common_name']}",
                                    **{"aria-label": f"{strings.get('misc_play_recording')}: {data['common_name']}"},
                                ),
                                className="play-icon-overlay",
                            ),
                            dcc.Link(
                                html.I(className="bi bi-bar-chart-fill"),
                                href=f"{cfg.SITE_ROOT}/species/{species}",
                                className="chart-icon-overlay",
                                title=f"{strings.get('misc_species_stats')}: {data['common_name']}",
                            ),
                            html.Div(
                                f"{strings.get('misc_photo')}: {data['image_author']}",
                                className="photo-author-overlay",
                            ),
                        ],
                        style={"position": "relative"},
                    ),
                    dbc.CardBody(
                        [
                            html.H5(data["common_name"], className="card-title"),
                            html.P(data["scientific_name"], className="card-subtitle mb-2 text-muted"),
                            dbc.Row(
                                [
                                    dbc.Col(
                                        [
                                            html.Div(f"{data['datetime']}", className="very-small-text"),
                                            html.Div(f"{data['recorder_field_id']}", className="very-small-text"),
                                        ],
                                        width=9,
                                    ),
                                    dbc.Col(
                                        html.Div(
                                            [
                                                html.Div(
                                                    data["score_text"],
                                                    className="confidence-score-text",
                                                ),
                                                html.Div(
                                                    className="confidence-score-bar",
                                                    style={
                                                        "--value": data["confidence"],
                                                        "--color": (
                                                            "#B31B1B"
                                                            if data["confidence"] < 33
                                                            else "#FF672E"
                                                            if data["confidence"] < 50
                                                            else "#FFBC10"
                                                            if data["confidence"] < 75
                                                            else "#D9EB6F"
                                                            if data["confidence"] < 85
                                                            else "#A3BC09"
                                                            if data["confidence"] < 90
                                                            else "#296239"
                                                        ),
                                                    },
                                                ),
                                            ],
                                            className="confidence-score-container",
                                        ),
                                        width=3,
                                        className="d-flex align-items-center justify-content-center",
                                    ),
                                ],
                                className="align-items-end",
                            ),
                            html.Data(id={"type": "recent-detections-output-placeholder", "index": idx}),
                        ]
                    ),
                ],
                className="mb-4 d-none d-md-block" if idx >= 4 and num_cards <= 8 else "mb-4",
                style={"width": "100%", "position": "relative"},
            ),
            width=12,
            sm=6,
            md=6,
            lg=4,
            xl=3,
        )
        cards.append(card)
        if len(cards) >= num_cards:
            break

    if not cards:
        placeholder = html.P(
            strings.get("misc_no_recent_detections"),
            className="text-muted",
            style={"text-align": "center", "width": "100%"},
        )
    else:
        placeholder = None

    data = html.Data(id="audio-data-list", value=json.dumps(datalist))

    if show_more:
        show_more_button = dbc.Button(
            strings.get("widget_recent_detections_show_more"),
            href=f"{cfg.SITE_ROOT}/detections",
            className="btn-href mt-3",
        )
        cards.append(dbc.Row(dbc.Col(show_more_button, width="auto", className="mx-auto"), className=" full-width"))

    return cards, placeholder, data


def register_recent_detections_callbacks(app):
    # Client-side callback for playing audio when play icon is clicked
    app.clientside_callback(
        """
        function(n_clicks, audio_id) {
            openPlayer(audio_id["index"]);
        }
        """,
        Output({"type": "recent-detections-output-placeholder", "index": MATCH}, "value"),
        [Input({"type": "recent-detections-play-icon", "index": MATCH}, "n_clicks")],
        [State({"type": "recent-detections-play-icon", "index": MATCH}, "id")],
        prevent_initial_call=True,
    )
