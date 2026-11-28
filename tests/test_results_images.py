"""Every image a results README embeds exists, is not empty and is what its extension says."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
READMES = sorted(ROOT.glob("results/*/README.md"))
LINK = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
STARTS = {".png": (b"\x89PNG\r\n\x1a\n",), ".svg": (b"<svg", b"<?xml")}


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.parent.name)
def test_embedded_images_exist(readme):
    for link in LINK.findall(readme.read_text()):
        if "://" in link:
            continue
        image = readme.parent / link
        assert image.is_file(), link
        head = image.read_bytes()[:64].lstrip()
        assert head, link
        starts = STARTS.get(image.suffix.lower())
        assert starts, f"{link}: unknown image type"
        assert head.startswith(starts), link
