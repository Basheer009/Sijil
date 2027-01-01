"""The stylesheet: what may move without end."""

import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "styles" / "app.css"
# Each is on something that leaves the page when its work is done: a list not
# read yet, a button at work, the launch screen.
LEAVES = {"shimmer", "spin", "splashBreathe"}


def test_only_what_leaves_the_page_moves_without_end():
    """An endless animation is a frame drawn 60 times a second for as long as
    it is on screen: one green dot took a quarter of a core (3.21)."""
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    endless = set()
    for value in re.findall(r"animation:\s*([^;}]+)", css):
        for one in value.split(","):
            if "infinite" in one.split():
                endless.add(one.split()[0])
    assert endless == LEAVES
    assert "animation-iteration-count: infinite" not in css
