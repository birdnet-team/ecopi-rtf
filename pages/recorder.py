import json

import dash_bootstrap_components as dbc
from dash import callback_context, dcc, html
from dash.dependencies import MATCH, Input, Output, State
from dash.exceptions import PreventUpdate

import config as cfg
from utils import data_processor as dp
from utils.strings import Strings
from widgets import active_species
from widgets.popup_player import popup_player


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


def _decimal(value, locale):
    """Format a number (or numeric string) with the locale's decimal separator; pass anything else through."""
    try:
        return dp.format_decimal(float(value), locale)
    except (TypeError, ValueError):
        return value


def _with_unit(value, unit):
    return "N/A" if value in (None, "N/A") else f"{value} {unit}"


def create_recorder_table_headers(locale):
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
                    id="recorder-date-header",
                    n_clicks=0,
                ),
                html.Th(
                    [
                        html.Div(
                            [strings.get("recorder_table_header_score"), html.I(className="bi bi-arrow-down-up")],
                            className="sortable-header",
                        )
                    ],
                    id="recorder-score-header",
                    n_clicks=0,
                ),
                html.Th(
                    [
                        html.Div(
                            [strings.get("recorder_table_header_species"), html.I(className="bi bi-arrow-down-up")],
                            className="sortable-header",
                        )
                    ],
                    id="recorder-species-header",
                    n_clicks=0,
                    className="species-column-header",
                ),
                html.Th(strings.get("recorder_table_header_audio")),
            ]
        )
    )


def recorder_page_header(recorder_id, locale):
    strings = Strings(locale)
    return html.Div(
        [
            html.Img(
                src=cfg.SITE_ROOT + "/assets/recorder_img/" + cfg.RECORDERS[int(recorder_id)]["img"],
                alt=f"{strings.get('nav_recorder')} #{recorder_id}",
                className="species-header-image",
            ),
            html.Div(
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.H3(
                                    f"{strings.get('nav_recorder')} #{recorder_id}", className="species-overlay-text"
                                ),
                                html.H5(
                                    strings.get("widget_units_habitat")
                                    + ": "
                                    + strings.get(cfg.RECORDERS[int(recorder_id)]["habitat"]),
                                    className="species-overlay-text",
                                ),
                            ],
                            width=12,
                        ),
                    ],
                    className="species-overlay-row",
                ),
                className="species-overlay",
            ),
        ],
        className="species-header",
    )


def display_recorder_page(recorder_id, locale):
    strings = Strings(locale)
    return html.Div(
        [
            dcc.Store(id="recorder-id-store", data=recorder_id),
            recorder_page_header(recorder_id, locale),
            html.Div(
                dbc.Spinner(color=cfg.PRIMARY_COLOR),
                id="recorder-loading-container",
            ),
            html.Div(
                [
                    dbc.Container(
                        [
                            html.Div(id="recorder-info-row"),
                            # Recorder note if exists
                            html.Div(
                                html.Div(
                                    strings.get(cfg.RECORDERS[int(recorder_id)]["note"]), className="recorder-note"
                                )
                                if "note" in cfg.RECORDERS[int(recorder_id)]
                                else html.Div(),
                                className="d-flex justify-content-left mt-3 mb-5"
                                if "note" in cfg.RECORDERS[int(recorder_id)]
                                else "d-none",
                            ),
                            html.Div(id="recorder-activity-plot"),
                            html.H5(
                                strings.get("main_recent_detections") + ":", className="recent-detections-heading mt-4"
                            ),
                            dbc.Table(
                                [
                                    create_recorder_table_headers(locale),
                                    html.Tbody(id="recorder-detections-table-body"),
                                ],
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
                    html.Div(id="recorder-detections-data-container"),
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
                id="recorder-main-content",
                style={"display": "none"},
            ),
            popup_player(locale),
        ],
        className="species-page-content",
        lang=locale,
    )


def register_recorder_callbacks(app):
    @app.callback(
        [
            Output("recorder-info-row", "children"),
            Output("recorder-activity-plot", "children"),
            Output("recorder-loading-container", "children"),
            Output("recorder-detections-table-body", "children"),
            Output("recorder-detections-data-container", "children"),
            Output("recorder-main-content", "style"),
            Output("recorder-loading-container", "style"),
            Output("recorder-stats-store", "data"),
            Output("recorder-data-store", "data"),
        ],
        [Input("recorder-id-store", "data")],
        [State("locale-store", "data")],
        prevent_initial_call=False,
    )
    def update_recorder_content(recorder_id, locale):
        strings = Strings(locale)

        if not recorder_id:
            raise PreventUpdate

        # Load recorder data
        recorder_id = int(recorder_id)
        recorder_info = dp.get_recorder_state(recorder_id, locale)
        total_detections = dp.get_total_detections(recorder_list=[recorder_id], days=-1, min_count=0)[
            "total_detections"
        ]
        recorder_stats = dp.get_species_stats(recorder_id=recorder_id, max_results=15)

        # Get additional species info for each detection
        for detection in recorder_stats:
            species_data = dp.get_species_data(detection["species_code"], locale)
            detection["common_name"] = species_data["common_name"]
            detection["scientific_name"] = species_data["scientific_name"]
            detection["species_thumbnail"] = species_data["thumbnail_url"]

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
                                f" {recorder_info['last_update'] if recorder_info else 'N/A'}",
                            ],
                            className="small-text",
                        ),
                    ],
                    width=6,
                ),
                dbc.Col(
                    [
                        html.H5(
                            f"{strings.get('widget_units_status')}: {recorder_info['current_status'].split(' | ')[-1] if recorder_info else 'N/A'}"
                        ),
                        html.H6(
                            [
                                f"{strings.get('widget_units_battery')}: {_with_unit(recorder_info.get('battery') if recorder_info else None, '%')}"
                            ],
                            className="small-text",
                        ),
                        html.H6(
                            [
                                f"{strings.get('widget_units_cpu_temp')}: {_with_unit(_decimal(recorder_info.get('cpu_temp') if recorder_info else None, locale), '°C')}"
                            ],
                            className="small-text",
                        ),
                    ],
                    width=6,
                    className="text-right",
                ),
            ],
            className="species-info-row",
        )

        # Create activity plot
        active_species_plot, _ = active_species.active_species_simple(
            locale, n=6, hours=7 * 24, recorder_list=[recorder_id]
        )
        if active_species_plot:
            active_species_plot = [
                html.H5(f"{strings.get('recorder_most_active_species')}:", className="recent-detections-heading mb-4"),
                active_species_plot,
            ]

        # Sort recorder stats by date
        recorder_stats = sorted(recorder_stats, key=lambda x: x["confidence"], reverse=True)

        # Create table rows
        rows = []
        data_list = []
        for idx, detection in enumerate(recorder_stats):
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
                                    html.Div(
                                        [
                                            html.Img(
                                                src=detection["species_thumbnail"],
                                                alt="",
                                                className="species-thumbnail hide-on-small-screens",
                                            ),
                                            html.Span(
                                                detection["common_name"],
                                                className="species-name truncate",  # Apply the truncate class here
                                            ),
                                            html.Span(
                                                html.I(className="bi bi-bar-chart-fill hide-on-small-screens"),
                                                style={"marginLeft": "auto"},
                                            ),
                                        ],
                                        className="species-column",
                                    ),
                                    href=f"{cfg.SITE_ROOT}/species/{detection['species_code']}",
                                    style={"cursor": "pointer", "textDecoration": "none", "color": "inherit"},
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
                                    id={"type": "recorder-play-icon", "index": idx},
                                ),
                                html.Data(id={"type": "recorder-output-placeholder", "index": idx}),
                            ],
                            className="text-center",
                        ),
                    ]
                )
            )

            # Create new data_list with sorted order
            detection_data = detection.copy()
            detection_data["common_name"] = detection["common_name"]
            detection_data["scientific_name"] = detection["scientific_name"]
            detection_data["confidence"] = detection["confidence"] * 10
            detection_data["score_text"] = _score_text(detection["confidence"], locale)
            detection_data["datetime"] = f"{strings.get('recorder_table_header_date')}: {detection_data['datetime']}"
            detection_data["recorder_field_id"] = (
                f"{strings.get('species_table_header_recorder')}: #{detection_data['recorder_field_id']}"
            )
            detection_data["share_data"] = dp.get_share_data(detection_data, locale)
            detection_data["share_error"] = strings.get("misc_share_error")
            data_list.append(detection_data)

        stored_data = {"recorder_info": recorder_info, "recorder_detections": total_detections, "data_list": data_list}

        if not rows:
            rows = [html.Tr(html.Td(strings.get("misc_no_recent_detections"), colSpan=4, className="text-muted py-4"))]

        return (
            info_row,
            active_species_plot,
            None,
            rows,
            html.Data(id="audio-data-list", value=json.dumps(data_list)),
            {"opacity": "1"},
            {"height": "0px"},
            recorder_stats,
            stored_data,
        )

    @app.callback(
        [
            Output("recorder-detections-table-body", "children", allow_duplicate=True),
            Output("recorder-detections-data-container", "children", allow_duplicate=True),
        ],
        [
            Input("recorder-date-header", "n_clicks"),
            Input("recorder-score-header", "n_clicks"),
            Input("recorder-species-header", "n_clicks"),
        ],
        [State("recorder-stats-store", "data"), State("recorder-data-store", "data"), State("locale-store", "data")],
        prevent_initial_call=True,
    )
    def sort_table(date_clicks, score_clicks, species_clicks, recorder_stats, recorder_data, locale):
        if not recorder_stats:
            raise PreventUpdate

        strings = Strings(locale)

        ctx = callback_context
        if not ctx.triggered:
            raise PreventUpdate

        trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]

        if trigger_id == "recorder-date-header":
            recorder_stats = sorted(
                recorder_stats, key=lambda x: x.get("datetime_utc") or x["datetime"], reverse=date_clicks % 2 == 0
            )
        elif trigger_id == "recorder-score-header":
            recorder_stats = sorted(recorder_stats, key=lambda x: x["confidence"], reverse=score_clicks % 2 == 0)
        elif trigger_id == "recorder-species-header":
            recorder_stats = sorted(recorder_stats, key=lambda x: x["species_code"], reverse=species_clicks % 2 == 0)

        rows = []
        data_list = []
        for idx, detection in enumerate(recorder_stats):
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
                                    html.Div(
                                        [
                                            html.Img(
                                                src=detection["species_thumbnail"],
                                                alt="",
                                                className="species-thumbnail hide-on-small-screens",
                                            ),
                                            html.Span(
                                                detection["common_name"],
                                                className="species-name truncate",  # Apply the truncate class here
                                            ),
                                            html.Span(
                                                html.I(className="bi bi-bar-chart-fill hide-on-small-screens"),
                                                style={"marginLeft": "auto"},
                                            ),
                                        ],
                                        className="species-column",
                                    ),
                                    href=f"{cfg.SITE_ROOT}/species/{detection['species_code']}",
                                    style={"cursor": "pointer", "textDecoration": "none", "color": "inherit"},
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
                                    id={"type": "recorder-play-icon", "index": idx},
                                ),
                                html.Data(id={"type": "recorder-output-placeholder", "index": idx}),
                            ],
                            className="text-center",
                        ),
                    ]
                )
            )

            # Create new data_list with sorted order
            detection_data = detection.copy()
            detection_data["common_name"] = detection["common_name"]
            detection_data["scientific_name"] = detection["scientific_name"]
            detection_data["confidence"] = detection["confidence"] * 10
            detection_data["score_text"] = _score_text(detection["confidence"], locale)
            detection_data["datetime"] = f"{strings.get('recorder_table_header_date')}: {detection_data['datetime']}"
            detection_data["recorder_field_id"] = (
                f"{strings.get('species_table_header_recorder')}: #{detection_data['recorder_field_id']}"
            )
            detection_data["share_data"] = dp.get_share_data(detection_data, locale)
            detection_data["share_error"] = strings.get("misc_share_error")
            data_list.append(detection_data)

        return [rows, html.Data(id="audio-data-list", value=json.dumps(data_list))]

    app.clientside_callback(
        """
        function(n_clicks, audio_id) {
            openPlayer(audio_id["index"]);
        }
        """,
        Output({"type": "recorder-output-placeholder", "index": MATCH}, "value"),
        [Input({"type": "recorder-play-icon", "index": MATCH}, "n_clicks")],
        [State({"type": "recorder-play-icon", "index": MATCH}, "id")],
        prevent_initial_call=True,
    )
