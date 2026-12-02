import dash_bootstrap_components as dbc
from dash import html


def dashboard_page_content(locale):
    return html.Div(
        [
            dbc.Container(
                [
                    html.H1("Dashboard", className="mt-0"),
                    html.P("This is the content for the Dashboard page."),
                ],
                fluid=True,
            ),
        ]
    )
