import os

from dash import dcc, html


def privacy_page_content(locale):

    # Construct the file path for the privacy policy markdown file
    file_path = f"assets/text/privacy_policy_{locale}.md"

    # Check if the file exists, if not, fall back to the English version
    if not os.path.exists(file_path):
        file_path = "assets/text/privacy_policy_en.md"
        locale = "en"

    # Read the privacy policy markdown file
    with open(file_path) as file:
        privacy_policy_md = file.read()

    return html.Div(
        [
            dcc.Markdown(privacy_policy_md, className="markdown-content", link_target="_blank"),
        ],
        className="main-content",
        lang=locale,  # lets the browser hyphenate long words (hyphens: auto)
    )
