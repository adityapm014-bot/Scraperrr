#!/usr/bin/env python3
"""Deterministic online newsletter scraper for Ben's Bites and The AI Rundown."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import defusedxml.ElementTree as ET
from lxml import etree as lxml_etree
from lxml import html as lxml_html

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.env_loader import load_config
from tools.normalizer import normalize_raw_item, to_iso_utc

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
MEDIA_NS = "{http://search.yahoo.com/mrss/}"
ATOM_NS = "{http://www.w3.org/2005/Atom}"

SOURCES: tuple[dict[str, Any], ...] = (
    {
        "source_id": "bens_bites",
        "source_name": "Ben's Bites",
        "source_type": "newsletter_substack",
        "endpoints": (
            {"kind": "rss", "url": "https://bensbites.substack.com/feed"},
            {"kind": "substack_json", "url": "https://bensbites.substack.com/api/v1/archive?sort=new&limit=20"},
            {"kind": "rss", "url": "https://www.bensbites.com/feed"},
        ),
    },
    {
        "source_id": "ai_rundown",
        "source_name": "The AI Rundown",
        "source_type": "newsletter_beehiiv",
        "endpoints": (
            {"kind": "rss", "url": "https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml"},
            {"kind": "beehiiv_html", "url": "https://www.therundown.ai/"},
        ),
    },
)

Fetcher = Callable[[str], bytes]


def default_http_fetcher(url: str, timeout: int = 20) -> bytes:
    """Fetch remote URL bytes using browser-compatible headers and strict timeout."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, application/json, text/html;q=0.9, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_xml_root(xml_bytes: bytes) -> Any:
    try:
        return ET.fromstring(xml_bytes)
    except ET.ParseError:
        parser = lxml_etree.XMLParser(resolve_entities=False, recover=True, no_network=True)
        return lxml_etree.fromstring(xml_bytes, parser=parser)


def _child_text(element: Any, *tags: str) -> str:
    for tag in tags:
        node = element.find(tag)
        if node is not None and node.text:
            return node.text.strip()
    return ""


def parse_rss_feed(xml_bytes: bytes, source: dict[str, Any], feed_url: str, fetched_at: str) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML bytes into RawSourceItem dictionaries."""
    root = _parse_xml_root(xml_bytes)
    channel = root.find("channel")
    items = channel.findall("item") if channel is not None else root.findall(f".//{ATOM_NS}entry")
    raw_items: list[dict[str, Any]] = []

    for item in items:
        is_atom = channel is None
        title = _child_text(item, f"{ATOM_NS}title" if is_atom else "title")
        link = _child_text(item, "link")
        if is_atom and not link:
            link_el = item.find(f"{ATOM_NS}link")
            if link_el is not None:
                link = (link_el.attrib.get("href") or "").strip()

        guid = _child_text(item, f"{ATOM_NS}id" if is_atom else "guid") or link
        pub_raw = _child_text(
            item,
            "pubDate",
            f"{DC_NS}date",
            f"{ATOM_NS}published",
            f"{ATOM_NS}updated",
        )
        author = _child_text(item, f"{DC_NS}creator", "author", f"{ATOM_NS}author/{ATOM_NS}name")
        summary_html = _child_text(item, "description", f"{ATOM_NS}summary")
        content_html = _child_text(item, f"{CONTENT_NS}encoded", f"{ATOM_NS}content")

        image_url: str | None = None
        enclosure = item.find("enclosure")
        if enclosure is not None and (enclosure.attrib.get("type") or "").startswith("image"):
            image_url = enclosure.attrib.get("url")
        if not image_url:
            media_node = item.find(f"{MEDIA_NS}content") or item.find(f"{MEDIA_NS}thumbnail")
            if media_node is not None:
                image_url = media_node.attrib.get("url")

        if not title or not link:
            continue

        raw_items.append(
            {
                "source_id": source["source_id"],
                "source_name": source["source_name"],
                "source_type": source["source_type"],
                "feed_url": feed_url,
                "raw_guid": guid,
                "raw_title": title,
                "raw_url": link,
                "raw_published_at": pub_raw,
                "raw_author": author or None,
                "raw_summary_html": summary_html or None,
                "raw_content_html": content_html or None,
                "raw_image_url": image_url,
                "fetched_at": fetched_at,
            }
        )
    return raw_items


def _extract_substack_posts(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [p for p in data if isinstance(p, dict)]
    if isinstance(data, dict):
        for key in ("posts", "items", "results"):
            val = data.get(key)
            if isinstance(val, list):
                return [p for p in val if isinstance(p, dict)]
    return []


def parse_substack_archive_json(
    raw_bytes: bytes,
    source: dict[str, Any],
    feed_url: str,
    fetched_at: str,
) -> list[dict[str, Any]]:
    """Parse Substack /api/v1/archive JSON list or dict wrapper into RawSourceItem dictionaries."""
    posts = _extract_substack_posts(json.loads(raw_bytes.decode("utf-8")))
    raw_items: list[dict[str, Any]] = []
    for post in posts:
        link = post.get("canonical_url") or ""
        title = post.get("title") or ""
        if not link or not title:
            continue
        authors = post.get("publishedBylines") or []
        author_name = authors[0].get("name") if authors and isinstance(authors[0], dict) else None
        raw_items.append(
            {
                "source_id": source["source_id"],
                "source_name": source["source_name"],
                "source_type": source["source_type"],
                "feed_url": feed_url,
                "raw_guid": str(post.get("id") or post.get("slug") or link),
                "raw_title": title,
                "raw_url": link,
                "raw_published_at": post.get("post_date") or "",
                "raw_author": author_name,
                "raw_summary_html": post.get("subtitle") or post.get("description"),
                "raw_content_html": post.get("body_html") or post.get("truncated_body_text"),
                "raw_image_url": post.get("cover_image"),
                "fetched_at": fetched_at,
            }
        )
    return raw_items


def parse_beehiiv_archive_html(
    raw_bytes: bytes,
    source: dict[str, Any],
    base_url: str,
    fetched_at: str,
    fetcher: Fetcher,
) -> list[dict[str, Any]]:
    """Discover Beehiiv RSS feed from HTML or parse /p/ post cards as a fallback."""
    doc = lxml_html.fromstring(raw_bytes)
    rss_hrefs = doc.xpath("//link[@rel='alternate' and contains(@type, 'rss')]/@href")
    for href in rss_hrefs:
        rss_url = urljoin(base_url, href)
        rss_bytes = fetcher(rss_url)
        items = parse_rss_feed(rss_bytes, source, rss_url, fetched_at)
        if items:
            return items

    raw_items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for anchor in doc.xpath("//a[contains(@href, '/p/')]"):
        href = urljoin(base_url, (anchor.get("href") or "").strip())
        if not href or href in seen_urls:
            continue
        title_nodes = anchor.xpath(".//h1|.//h2|.//h3|.//h4")
        title = title_nodes[0].text_content().strip() if title_nodes else anchor.text_content().strip()
        if not title or len(title) < 6:
            continue
        seen_urls.add(href)
        time_nodes = anchor.xpath(".//time/@datetime")
        raw_items.append(
            {
                "source_id": source["source_id"],
                "source_name": source["source_name"],
                "source_type": source["source_type"],
                "feed_url": base_url,
                "raw_guid": href,
                "raw_title": title,
                "raw_url": href,
                "raw_published_at": time_nodes[0] if time_nodes else fetched_at,
                "raw_author": None,
                "raw_summary_html": None,
                "raw_content_html": None,
                "raw_image_url": None,
                "fetched_at": fetched_at,
            }
        )
    return raw_items


def _fetch_endpoint_items(
    endpoint: dict[str, str],
    source: dict[str, Any],
    fetched_at: str,
    fetcher: Fetcher,
) -> list[dict[str, Any]]:
    raw_bytes = fetcher(endpoint["url"])
    kind = endpoint["kind"]
    if kind == "rss":
        return parse_rss_feed(raw_bytes, source, endpoint["url"], fetched_at)
    if kind == "substack_json":
        return parse_substack_archive_json(raw_bytes, source, endpoint["url"], fetched_at)
    if kind == "beehiiv_html":
        return parse_beehiiv_archive_html(raw_bytes, source, endpoint["url"], fetched_at, fetcher)
    raise ValueError(f"Unsupported endpoint kind: {kind}")


def scrape_source(
    source_cfg: dict[str, Any],
    window_hours: int = 24,
    fetcher: Fetcher | None = None,
    now_utc: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Scrape a single newsletter source with endpoint fallbacks and error isolation."""
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fetched_at = to_iso_utc(ref_now)
    http_fetch = fetcher or default_http_fetcher

    errors: list[str] = []
    raw_items: list[dict[str, Any]] = []
    used_endpoint: str | None = None

    for endpoint in source_cfg["endpoints"]:
        try:
            items = _fetch_endpoint_items(endpoint, source_cfg, fetched_at, http_fetch)
            if items:
                raw_items = items
                used_endpoint = endpoint["url"]
                break
            errors.append(f"{endpoint['url']}: returned 0 items")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, Exception) as exc:
            errors.append(f"{endpoint['url']}: {type(exc).__name__}: {exc}")

    if not raw_items and errors:
        return [], [], {
            "status": "error",
            "endpoint_used": None,
            "fetched_count": 0,
            "within_24h_count": 0,
            "new_count": 0,
            "error": " | ".join(errors),
        }

    normalized = [normalize_raw_item(item, window_hours=window_hours, now_utc=ref_now) for item in raw_items]
    within_24h_count = sum(1 for item in normalized if item["is_within_24h"])
    return raw_items, normalized, {
        "status": "ok",
        "endpoint_used": used_endpoint,
        "fetched_count": len(normalized),
        "within_24h_count": within_24h_count,
        "new_count": 0,
        "error": None,
    }


def run_scrape(
    window_hours: int = 24,
    fetcher: Fetcher | None = None,
    only_within_window: bool = True,
    now_utc: datetime | None = None,
    tmp_dir: Path | None = None,
) -> dict[str, Any]:
    """Run all configured newsletter scrapers and persist raw debug artifact in .tmp/."""
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cfg = load_config()
    target_tmp = tmp_dir or cfg.tmp_dir
    target_tmp.mkdir(parents=True, exist_ok=True)

    all_raw: list[dict[str, Any]] = []
    all_articles: list[dict[str, Any]] = []
    sources_status: dict[str, Any] = {}

    for source_cfg in SOURCES:
        raw_items, normalized, status_meta = scrape_source(
            source_cfg,
            window_hours=window_hours,
            fetcher=fetcher,
            now_utc=ref_now,
        )
        all_raw.extend(raw_items)
        filtered = [a for a in normalized if a["is_within_24h"]] if only_within_window else normalized
        all_articles.extend(filtered)
        sources_status[source_cfg["source_id"]] = status_meta

    raw_dump_path = target_tmp / "last_raw_scrape.json"
    raw_dump_path.write_text(
        json.dumps(
            {
                "fetched_at": to_iso_utc(ref_now),
                "window_hours": window_hours,
                "sources": sources_status,
                "raw_items": all_raw,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "ran_at": to_iso_utc(ref_now),
        "window_hours": window_hours,
        "sources": sources_status,
        "articles": all_articles,
    }


def main() -> int:
    """CLI entrypoint for running newsletter scraping standalone."""
    parser = argparse.ArgumentParser(description="Scrape Ben's Bites and The AI Rundown newsletters.")
    parser.add_argument("--window-hours", type=int, default=24, help="Freshness window in hours (default: 24)")
    parser.add_argument("--include-older", action="store_true", help="Include articles older than the 24h window")
    args = parser.parse_args()

    result = run_scrape(window_hours=args.window_hours, only_within_window=not args.include_older)
    print(json.dumps(result, indent=2))
    has_ok = any(src["status"] == "ok" for src in result["sources"].values())
    return 0 if has_ok else 1


if __name__ == "__main__":
    sys.exit(main())
