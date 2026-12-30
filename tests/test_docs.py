"""Checks that the documentation covers everything a user can call, set or read"""

import json
import re
from pathlib import Path

from enviroApi.api import app
from enviroApi.config import Variable_Units
from enviroApi.options import API_KEY_VARIABLE, BUILT_IN_CONFIG, build_parser

DOCS = Path(__file__).parent.parent / "docs"
PAGES = {page.stem: page.read_text(encoding="utf-8") for page in DOCS.glob("*.md")}


def test_every_endpoint_has_a_section():
    headings = set(re.findall(r"^#+ `(\w+ /\S*)`$", PAGES["using-the-api"], re.M))
    endpoints = {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    assert headings == endpoints


def test_every_option_is_explained():
    options = {o for a in build_parser()._actions for o in a.option_strings}
    options = {o for o in options if o.startswith("--")} - {"--help"}
    rows = set(re.findall(r"^\| `([\w-]+)` \|", PAGES["options"], re.M))
    assert options | {API_KEY_VARIABLE} <= rows


def test_every_setting_is_explained():
    names = set(re.findall(r"`(\w+)`", PAGES["options"]))
    assert set(json.loads(BUILT_IN_CONFIG.read_text())) <= names


def test_every_reading_is_explained():
    names = set(re.findall(r"`([\w.]+)`", PAGES["understanding-readings"]))
    assert set(Variable_Units().variables) <= names


def test_every_page_is_listed():
    llms = (DOCS / "llms.txt").read_text(encoding="utf-8")
    for name in set(PAGES) - {"index"}:
        assert f"({name}.md)" in llms
        assert re.search(rf"^{name}$", PAGES["index"], re.M)
