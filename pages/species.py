import json

import dash_bootstrap_components as dbc
from dash import callback_context, dcc, html
from dash.dependencies import MATCH, Input, Output, State
from dash.exceptions import PreventUpdate

import config as cfg
from utils import data_processor as dp
from utils import plots
from utils.strings import Strings
from widgets.popup_player import popup_player
from widgets.site_activity import get_site_activity_map


def get_confidence_color(confidence):
    if confidence < 33:
        return "#B31B1B"
    elif confidence < 50:
        return "#FF672E"
    elif confidence < 75:
        return "#FFBC10"
    elif confidence < 85:
        return "#D9EB6F"
    elif confidence < 90:
        return "#A3BC09"
    else:
        return "#296239"


def _score_text(confidence, locale):
    """Score (0-10) truncated to one decimal, with the locale's decimal separator."""
    return dp.format_decimal(int(confidence * 10) / 10.0, locale)


def _date_cell(text):
    """Keep date and time on one line each so narrow tables wrap between them, not mid-date."""
    date, sep, time = text.partition(" - ")
    if not sep:
        return text
    return [html.Span(f"{date} -", className="text-nowrap"), " ", html.Span(time, className="text-nowrap")]


def create_table_headers(locale):
    strings = Strings(locale)
    return html.Thead(
        html.Tr(
            [
                html.Th(
                    [
                        html.Div(
                            [strings.get("recorder_table_header_date"), html.I(className="bi bi-arrow-down-up")],
                            className="sortable-header",
                        )
                    ],
                    id="date-header",
                    n_clicks=0,
                ),
                html.Th(
                    [
                        html.Div(
                            [strings.get("recorder_table_header_score"), html.I(className="bi bi-arrow-down-up")],
                            className="sortable-header",
                        )
                    ],
                    id="score-header",
                    n_clicks=0,
                ),
                html.Th(
                    [
                        html.Div(
                            [strings.get("species_table_header_recorder"), html.I(className="bi bi-arrow-down-up")],
                            className="sortable-header",
                        )
                    ],
                    id="recorder-header",
                    n_clicks=0,
                ),
                html.Th(strings.get("recorder_table_header_audio")),
            ]
        )
    )


def species_page_header(species_data, locale):
    strings = Strings(locale)
    return html.Div(
        [
            html.Img(
                src=species_data["image_url_highres"], alt=species_data["common_name"], className="species-header-image"
            ),
            html.Div(
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.H3(f"{species_data['common_name']}", className="species-overlay-text"),
                                html.H5(f"{species_data['scientific_name']}", className="species-overlay-text"),
                            ],
                            width=12,
                            md=8,
                        ),
                        dbc.Col(
                            [
                                html.H6(
                                    f"{strings.get('misc_photo')}: {species_data['image_author']}{species_data['ml_asset_id']}",
                                    className="super-small-text species-overlay-text",
                                ),
                            ],
                            width=12,
                            md=4,
                            className="d-flex align-items-end justify-content-end mt-1 mt-md-0",
                        ),
                    ],
                    className="species-overlay-row",
                ),
                className="species-overlay",
            ),
        ],
        className="species-header",
    )


def display_species_page(species_id, locale):
    species_data = dp.get_species_data(species_id, locale)
    strings = Strings(locale)
    return html.Div(
        [
            dcc.Store(id="species-id-store", data=species_id),
            species_page_header(species_data, locale),
            html.Div(
                dbc.Spinner(color=cfg.PRIMARY_COLOR),
                id="species-loading-container",
            ),
            # Hide initial content
            html.Div(
                [
                    dbc.Container(
                        [
                            html.Div(id="species-info-row"),
                            html.H5(
                                f"{strings.get('species_weekly_detections')}:",
                                className="recent-detections-heading mb-2",
                            ),
                            html.Div(id="species-activity-plot"),
                            html.H5(f"{strings.get('det_recent_detections')}:", className="recent-detections-heading"),
                            dbc.Table(
                                [create_table_headers(locale), html.Tbody(id="detections-table-body")],
                                bordered=True,
                                hover=True,
                                responsive=True,
                                striped=True,
                                className="detections-table",
                            ),
                        ],
                        fluid=True,
                        className="species-main-content",
                    ),
                    html.Div(id="detections-data-container"),
                    html.Div(id="site-activity-map-container"),  # Initially hide the map
                    html.Div(
                        html.A(
                            [
                                html.I(className="bi bi-arrow-up-circle"),
                                " " + strings.get("misc_back_to_top"),
                            ],
                            href="#",
                            className="back-to-top-link",
                        ),
                        id="back-to-top-link",  # Assign an ID to the "Back to top" link
                        className="d-flex justify-content-end p-4",
                    ),
                ],
                id="species-main-content",
                style={"display": "none"},
            ),  # Hide initially
            popup_player(locale),
        ],
        className="species-page-content",
        lang=locale,
    )


def register_species_callbacks(app):
    @app.callback(
        [
            Output("species-info-row", "children"),
            Output("species-activity-plot", "children"),
            Output("species-loading-container", "children"),
            Output("detections-table-body", "children"),
            Output("detections-data-container", "children"),
            Output("species-main-content", "style"),
            Output("species-loading-container", "style"),
            Output("species-stats-store", "data"),
            Output("species-data-store", "data"),
            Output("site-activity-map-container", "children"),  # Add this output
        ],
        [Input("species-id-store", "data")],
        [State("locale-store", "data")],
        prevent_initial_call=False,
    )
    def update_species_content(species_id, locale):
        if not species_id:
            raise PreventUpdate

        strings = Strings(locale)

        # Load all required data
        species_data = dp.get_species_data(species_id, locale)
        species_stats = dp.get_species_stats(species_id, min_conf=0.5, hours=24 * 30, max_results=10)
        total_detections = dp.get_total_detections(species_list=[species_id], days=-1, min_count=0)["total_detections"]
        # activity_data = dp.get_most_active_species(n=1, min_conf=0.5, hours=24*30, species_list=[species_id], min_count=0, locale=locale)
        weekly_detection_data = dp.get_weekly_detections(species_code=species_id, locale=locale)

        # Create info row
        info_row = dbc.Row(
            [
                dbc.Col(
                    [
                        html.H5(
                            f"{dp.format_number(total_detections, locale)} {strings.get('recorder_total_detections')}"
                        ),
                        html.H6(
                            [
                                html.I(className="bi bi-clock"),
                                f" {dp.get_last_detection_datetime(species_id, locale=locale)}",
                            ],
                            className="small-text",
                        ),
                    ],
                    width=9,
                    xs=7,
                ),
                dbc.Col(
                    html.A(
                        strings.get("species_learn_more"),
                        href=species_data["ebird_url"],
                        target="_blank",
                        className="btn btn-href learn-more-btn",
                    ),
                    width=3,
                    xs=5,
                    className="d-flex align-items-start justify-content-end",
                ),
            ],
            className="species-info-row",
        )

        # Create activity plot
        # hourly_plot = plots.get_hourly_detections_plot(activity_data[species_id]['detections'], plot_sun_moon=True)
        # plot = dcc.Graph(
        #    figure=hourly_plot,
        #    config={"displayModeBar": False, "staticPlot": True},
        #    className="species-daily-activity-plot"
        # )

        # Create weekly detections plot
        weekly_plot = plots.get_weekly_detections_plot(weekly_detection_data, locale)
        plot = dcc.Graph(
            figure=weekly_plot,
            config={"displayModeBar": False, "staticPlot": True},
            className="species-weekly-detections-plot",
        )

        # Sort species stats by score
        species_stats = sorted(species_stats, key=lambda x: x["confidence"], reverse=True)

        # Create table rows
        rows = []
        data_list = []
        for idx, detection in enumerate(species_stats):
            rows.append(
                html.Tr(
                    [
                        html.Td(_date_cell(detection["datetime"]), className="date-cell"),
                        html.Td(
                            [
                                html.Span(
                                    className="confidence-dot",
                                    style={"backgroundColor": get_confidence_color(detection["confidence"] * 10)},
                                ),
                                f" {_score_text(detection['confidence'], locale)}",
                            ]
                        ),
                        html.Td(
                            [
                                dcc.Link(
                                    html.Div(f"#{detection['recorder_field_id']}", className="recorder-cell"),
                                    href=f"{cfg.SITE_ROOT}/recorder/{detection['recorder_field_id']}",
                                    style={
                                        "cursor": "pointer",
                                        "textDecoration": "none",
                                        "color": "inherit",
                                        "display": "block",
                                    },
                                )
                            ]
                        ),
                        html.Td(
                            [
                                html.A(
                                    html.I(className="bi bi-play-circle-fill"),
                                    target="_blank",
                                    className="play-button",
                                    role="button",
                                    title=strings.get("misc_play_recording"),
                                    **{"aria-label": strings.get("misc_play_recording")},
                                    id={"type": "species-play-icon", "index": idx},
                                ),
                                html.Data(id={"type": "species-output-placeholder", "index": idx}),
                            ],
                            className="text-center",
                        ),
                    ]
                )
            )

            detection_data = detection.copy()
            detection_data["common_name"] = species_data["common_name"]
            detection_data["scientific_name"] = species_data["scientific_name"]
            detection_data["confidence"] = detection_data["confidence"] * 10
            detection_data["score_text"] = _score_text(detection["confidence"], locale)
            detection_data["datetime"] = f"{strings.get('recorder_table_header_date')}: {detection_data['datetime']}"
            detection_data["recorder_field_id"] = (
                f"{strings.get('species_table_header_recorder')}: #{detection_data['recorder_field_id']}"
            )
            detection_data["share_data"] = dp.get_share_data(detection_data, locale)
            detection_data["share_error"] = strings.get("misc_share_error")
            data_list.append(detection_data)

        # Get the site activity map
        site_activity_map = get_site_activity_map(species_id, locale)

        if not rows:
            rows = [html.Tr(html.Td(strings.get("misc_no_recent_detections"), colSpan=4, className="text-muted py-4"))]

        return (
            info_row,
            plot,
            None,
            rows,
            html.Data(id="audio-data-list", value=json.dumps(data_list)),
            {"opacity": "1"},
            {"height": "0px"},
            species_stats,  # Store stats
            species_data,  # Store data
            site_activity_map,  # Add this return value
        )

    @app.callback(
        [
            Output("detections-table-body", "children", allow_duplicate=True),
            Output("detections-data-container", "children", allow_duplicate=True),
        ],
        [Input("date-header", "n_clicks"), Input("score-header", "n_clicks"), Input("recorder-header", "n_clicks")],
        [State("species-stats-store", "data"), State("species-data-store", "data"), State("locale-store", "data")],
        prevent_initial_call=True,
    )
    def sort_table(date_clicks, score_clicks, recorder_clicks, species_stats, species_data, locale):
        if not species_stats:
            raise PreventUpdate

        strings = Strings(locale)

        ctx = callback_context
        if not ctx.triggered:
            raise PreventUpdate

        trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]

        if trigger_id == "date-header":
            species_stats = sorted(
                species_stats, key=lambda x: x.get("datetime_utc") or x["datetime"], reverse=date_clicks % 2 == 0
            )
        elif trigger_id == "score-header":
            species_stats = sorted(species_stats, key=lambda x: x["confidence"], reverse=score_clicks % 2 == 0)
        elif trigger_id == "recorder-header":
            species_stats = sorted(
                species_stats, key=lambda x: x["recorder_field_id"], reverse=recorder_clicks % 2 == 0
            )

        rows = []
        data_list = []
        for idx, detection in enumerate(species_stats):
            rows.append(
                html.Tr(
                    [
                        html.Td(_date_cell(detection["datetime"]), className="date-cell"),
                        html.Td(
                            [
                                html.Span(
                                    className="confidence-dot",
                                    style={"backgroundColor": get_confidence_color(detection["confidence"] * 10)},
                                ),
                                f" {_score_text(detection['confidence'], locale)}",
                            ]
                        ),
                        html.Td(
                            [
                                dcc.Link(
                                    html.Div(f"#{detection['recorder_field_id']}", className="recorder-cell"),
                                    href=f"{cfg.SITE_ROOT}/recorder/{detection['recorder_field_id']}",
                                    style={
                                        "cursor": "pointer",
                                        "textDecoration": "none",
                                        "color": "inherit",
                                        "display": "block",
                                    },
                                )
                            ]
                        ),
                        html.Td(
                            [
                                html.A(
                                    html.I(className="bi bi-play-circle-fill"),
                                    target="_blank",
                                    className="play-button",
                                    role="button",
                                    title=strings.get("misc_play_recording"),
                                    **{"aria-label": strings.get("misc_play_recording")},
                                    id={"type": "species-play-icon", "index": idx},
                                ),
                                html.Data(id={"type": "species-output-placeholder", "index": idx}),
                            ],
                            className="text-center",
                        ),
                    ]
                )
            )

            # Create new data_list with sorted order
            detection_data = detection.copy()
            detection_data["common_name"] = species_data["common_name"]
            detection_data["scientific_name"] = species_data["scientific_name"]
            detection_data["confidence"] = detection_data["confidence"] * 10
            detection_data["score_text"] = _score_text(detection["confidence"], locale)
            detection_data["datetime"] = f"{strings.get('recorder_table_header_date')}: {detection_data['datetime']}"
            detection_data["recorder_field_id"] = (
                f"{strings.get('species_table_header_recorder')}: #{detection_data['recorder_field_id']}"
            )
            detection_data["share_data"] = dp.get_share_data(detection_data, locale)
            detection_data["share_error"] = strings.get("misc_share_error")
            data_list.append(detection_data)

        # Return both rows and updated audio data list
        return [rows, html.Data(id="audio-data-list", value=json.dumps(data_list))]

    app.clientside_callback(
        """
        function(n_clicks, audio_id) {
            openPlayer(audio_id["index"]);
        }
        """,
        Output({"type": "species-output-placeholder", "index": MATCH}, "value"),
        [Input({"type": "species-play-icon", "index": MATCH}, "n_clicks")],
        [State({"type": "species-play-icon", "index": MATCH}, "id")],
        prevent_initial_call=True,
    )
