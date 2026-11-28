"""A results folder's dev-summary.html must agree with the tables of its README.md."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).parent.parent / "results").glob("*/dev-summary.html"))
VOID = {"meta", "br", "link", "img", "hr", "input"}
FIGURES = r"\d+\.\d+ / \d+\.\d+ / \d+\.\d+"


class Rows(HTMLParser):
    """Collects the text of every table row and checks that tags close in order."""

    def __init__(self):
        super().__init__()
        self.open, self.rows, self.text = [], [], ""

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.open.append(tag)
        if tag == "tr":
            self.rows.append("")

    def handle_endtag(self, tag):
        assert self.open and self.open.pop() == tag, f"</{tag}> closes nothing or the wrong tag"

    def handle_data(self, data):
        self.text += data
        if "tr" in self.open:
            self.rows[-1] += data + " "


def test_there_is_a_page_to_check():
    assert PAGES


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.parent.name)
def test_page_is_well_formed_and_matches_readme(page):
    parser = Rows()
    parser.feed(page.read_text())
    parser.close()
    assert not parser.open, f"unclosed tags: {parser.open}"

    readme = (page.parent / "README.md").read_text()
    # README rows of the form | label | downloads | low / median / high | ... |
    expected = re.findall(rf"^\|[^|]*\| (\d+) \| ({FIGURES}) \|", readme, re.M)
    assert expected, "the README has no result table of the expected form"
    found = [(m[1], m[2]) for row in parser.rows if (m := re.search(rf"(\d+)\s+({FIGURES})", row))]
    assert sorted(found) == sorted(expected)

    # every 'median X MB' of the README's comparison tables is quoted on the page
    page_text = " ".join(parser.text.split())
    for value in re.findall(r"median (\d+\.\d) MB", readme):
        assert value in page_text, f"median {value} MB of the README is not on the page"
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", page.read_text()), "the page holds an IP address"
