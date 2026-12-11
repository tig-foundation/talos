"""The README is also the PyPI project page (`readme = "README.md"`).

A relative link or a bare `#anchor` resolves against pypi.org there, not
GitHub, so every link in the README is an absolute URL (#70).
"""

import re
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


def test_every_readme_link_is_absolute():
    # mutation: a `[text](#anchor)` or `[text](docs/x.md)` link in README fails this
    targets = re.findall(r"\]\(([^)\s]+)\)", README.read_text(encoding="utf-8"))
    assert targets, "no links found: the pattern no longer matches the README"
    relative = [t for t in targets if not t.startswith(("https://", "http://"))]
    assert not relative, f"relative README links break on PyPI: {relative}"
