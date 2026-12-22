"""Save allowed docs pages as markdown, with URL, time and hash.

The snapshot is the agent's only source of documentation. Pages outside
docs_allowed are never fetched.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from markdownify import markdownify


@dataclass
class DocPage:
    url: str
    title: str = ""
    markdown: str = ""
    fetched_at: str = ""
    content_hash: str = ""


@dataclass
class Snapshot:
    target_name: str
    docs_start: str
    docs_allowed: list[str]
    pages: list[DocPage] = field(default_factory=list)
    snapshot_hash: str = ""

    def find_page(self, url: str) -> DocPage | None:
        for page in self.pages:
            if page.url == url:
                return page
        return None


def _is_allowed(url: str, allowed_prefixes: list[str]) -> bool:
    """Check if a URL falls under any allowed prefix."""
    return any(url.startswith(prefix) for prefix in allowed_prefixes)


def _extract_links(html: str, base_url: str) -> list[str]:
    """Extract href links from HTML, resolved against base_url."""
    links = []
    for match in re.finditer(r'href=["\']([^"\']+)["\']', html):
        href = match.group(1)
        if href.startswith("#") or href.startswith("mailto:") or href.startswith("javascript:"):
            continue
        full = urljoin(base_url, href)
        # Strip fragments
        full = full.split("#")[0]
        if full not in links:
            links.append(full)
    return links


def _fetch_page(url: str) -> DocPage:
    """Fetch a single page and convert to markdown."""
    resp = requests.get(url, timeout=30, headers={"User-Agent": "ftm-snapshot/0.1"})
    resp.raise_for_status()
    html = resp.text

    md = markdownify(html, heading_style="ATX", strip=["script", "style"])
    # Clean up excessive whitespace
    md = re.sub(r"\n{3,}", "\n\n", md)

    title = ""
    title_match = re.search(r"<title>([^<]+)</title>", html, re.IGNORECASE)
    if title_match:
        title = title_match.group(1).strip()

    content_hash = hashlib.sha256(md.encode()).hexdigest()[:16]
    now = datetime.now(UTC).isoformat()

    return DocPage(
        url=url,
        title=title,
        markdown=md,
        fetched_at=now,
        content_hash=content_hash,
    )


def take_snapshot(
    target_name: str,
    docs_start: str,
    docs_allowed: list[str],
    max_pages: int = 20,
) -> Snapshot:
    """Crawl allowed docs pages starting from docs_start.

    Follows links within docs_allowed prefixes, up to max_pages.
    """
    snapshot = Snapshot(
        target_name=target_name,
        docs_start=docs_start,
        docs_allowed=docs_allowed,
    )

    visited: set[str] = set()
    queue = [docs_start]

    while queue and len(snapshot.pages) < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        if not _is_allowed(url, docs_allowed):
            continue
        visited.add(url)

        try:
            page = _fetch_page(url)
            snapshot.pages.append(page)
        except Exception:
            continue

    # Compute overall hash
    all_hashes = "".join(p.content_hash for p in snapshot.pages)
    snapshot.snapshot_hash = hashlib.sha256(all_hashes.encode()).hexdigest()[:16]

    return snapshot


def save_snapshot(snapshot: Snapshot, base_dir: str | Path) -> Path:
    """Save snapshot to disk as JSON."""
    base = Path(base_dir)
    out_dir = base / "snapshots" / snapshot.target_name
    out_dir.mkdir(parents=True, exist_ok=True)

    out_file = out_dir / f"{snapshot.snapshot_hash}.json"
    data = {
        "target_name": snapshot.target_name,
        "docs_start": snapshot.docs_start,
        "docs_allowed": snapshot.docs_allowed,
        "snapshot_hash": snapshot.snapshot_hash,
        "pages": [asdict(p) for p in snapshot.pages],
    }
    out_file.write_text(json.dumps(data, indent=2))
    return out_file


def load_snapshot(path: str | Path) -> Snapshot:
    """Load a snapshot from JSON."""
    data = json.loads(Path(path).read_text())
    pages = [DocPage(**p) for p in data["pages"]]
    return Snapshot(
        target_name=data["target_name"],
        docs_start=data["docs_start"],
        docs_allowed=data["docs_allowed"],
        pages=pages,
        snapshot_hash=data["snapshot_hash"],
    )


class LocalSnapshot:
    """A snapshot from local fixture files (for testing without network)."""

    def __init__(self, docs_dir: str | Path, allowed_files: list[str]) -> None:
        self.docs_dir = Path(docs_dir)
        self.allowed_files = allowed_files
        self.pages: list[DocPage] = []
        self.snapshot_hash = ""
        self._load()

    def _load(self) -> None:
        for fname in self.allowed_files:
            path = self.docs_dir / fname
            if path.exists():
                content = path.read_text()
                h = hashlib.sha256(content.encode()).hexdigest()[:16]
                self.pages.append(
                    DocPage(
                        url=fname,
                        title=fname,
                        markdown=content,
                        fetched_at=datetime.now(UTC).isoformat(),
                        content_hash=h,
                    )
                )
        all_h = "".join(p.content_hash for p in self.pages)
        self.snapshot_hash = hashlib.sha256(all_h.encode()).hexdigest()[:16]

    def find_page(self, url: str) -> DocPage | None:
        for page in self.pages:
            if page.url == url:
                return page
        return None
