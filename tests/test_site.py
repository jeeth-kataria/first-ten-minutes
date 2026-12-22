"""Tests for site.py — static site builder."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from ftm.models import Target
from ftm.site import build_site


def make_published_target(name: str = "test-tool") -> Target:
    return Target(
        name=name,
        company="Test Inc",
        repo="https://github.com/test/test",
        docs_start="https://docs.test.com/quickstart",
        docs_allowed=["https://docs.test.com/"],
        goal="Install and run the tool.",
        check="exit 0",
        publish=True,
        notified_on=dt.date(2026, 12, 20),
    )


def make_unpublished_target(name: str = "secret-tool") -> Target:
    return Target(
        name=name,
        company="Secret Inc",
        repo="https://github.com/secret/secret",
        docs_start="https://docs.secret.com/quickstart",
        docs_allowed=["https://docs.secret.com/"],
        goal="Install the secret tool.",
        check="exit 0",
        publish=False,
    )


def test_site_builds_published_only(tmp_path: Path) -> None:
    """Only published targets appear in the output."""
    published = make_published_target("good-tool")
    unpublished = make_unpublished_target("secret-tool")

    out = build_site(tmp_path, [published, unpublished])

    assert (out / "index.html").exists()
    assert (out / "methods.html").exists()
    assert (out / "style.css").exists()
    assert (out / "good-tool.html").exists()
    assert not (out / "secret-tool.html").exists()


def test_unpublished_name_absent(tmp_path: Path) -> None:
    """An unpublished startup's name appears nowhere in the output."""
    published = make_published_target("good-tool")
    unpublished = make_unpublished_target("secret-tool")

    out = build_site(tmp_path, [published, unpublished])

    for html_file in out.glob("*.html"):
        content = html_file.read_text()
        assert "secret-tool" not in content
        assert "Secret Inc" not in content


def test_site_has_methods_page(tmp_path: Path) -> None:
    out = build_site(tmp_path, [make_published_target()])
    methods = (out / "methods.html").read_text()
    assert "Sample size" in methods
    assert "small sample" in methods
    assert "Known limits" in methods


def test_site_mobile_friendly(tmp_path: Path) -> None:
    """Pages have a viewport meta tag for mobile."""
    out = build_site(tmp_path, [make_published_target()])
    index = (out / "index.html").read_text()
    assert "viewport" in index
    assert "width=device-width" in index


def test_site_no_build_step(tmp_path: Path) -> None:
    """Output is plain HTML + CSS, no JS framework files."""
    out = build_site(tmp_path, [make_published_target()])
    files = list(out.iterdir())
    extensions = {f.suffix for f in files}
    assert extensions <= {".html", ".css"}
