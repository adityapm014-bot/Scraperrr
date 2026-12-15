#!/usr/bin/env python3
"""Phase 2 Link Check: Verify live connectivity to Ben's Bites and The AI Rundown."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import defusedxml.ElementTree as ET
from dateutil import parser as date_parser
from lxml import html as lxml_html

ROOT_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = ROOT_DIR / ".tmp"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

TARGETS = [
    {
        "source_id": "bens_bites",
        "label": "Ben's Bites Substack RSS",
        "url": "https://bensbites.substack.com/feed",
        "kind": "rss",
    },
    {
        "source_id": "bens_bites",
        "label": "Ben's Bites Substack Archive API",
        "url": "https://bensbites.substack.com/api/v1/archive?sort=new&limit=5",
        "kind": "substack_json",
    },
    {
        "source_id": "bens_bites",
        "label": "Ben's Bites Custom Domain",
        "url": "https://www.bensbites.com/",
        "kind": "html",
    },
    {
        "source_id": "ai_rundown",
        "label": "The AI Rundown Beehiiv RSS",
        "url": "https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml",
        "kind": "rss",
    },
    {
        "source_id": "ai_rundown",
        "label": "The AI Rundown Website",
        "url": "https://www.therundown.ai/",
        "kind": "html",
    },
]


def fetch_url(url: str, timeout: int = 20) -> tuple[int, str, str, bytes]:
    """Fetch URL with browser-like User-Agent and return status, final_url, content_type, body."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, application/json, text/html;q=0.9, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.geturl(), resp.headers.get("Content-Type", ""), resp.read()


def parse_rss_sample(raw: bytes) -> dict[str, Any]:
    """Extract sample titles, dates, and discovered image/link fields from RSS/Atom XML."""
    root = ET.fromstring(raw)
    channel = root.find("channel")
    items = channel.findall("item") if channel is not None else root.findall(".//{http://www.w3.org/2005/Atom}entry")
    samples: list[dict[str, Any]] = []
    for item in items[:3]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or item.findtext("{http://www.w3.org/2005/Atom}updated") or "").strip()
        pub_iso = None
        if pub_raw:
            try:
                dt = date_parser.parse(pub_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                pub_iso = dt.astimezone(timezone.utc).isoformat()
            except (ValueError, TypeError):
                pub_iso = None
        enclosure = item.find("enclosure")
        samples.append(
            {
                "title": title,
                "link": link,
                "pub_raw": pub_raw,
                "pub_utc": pub_iso,
                "enclosure_url": enclosure.attrib.get("url") if enclosure is not None else None,
            }
        )
    return {"item_count": len(items), "samples": samples}


def parse_substack_json_sample(raw: bytes) -> dict[str, Any]:
    """Extract sample post metadata from Substack archive JSON API."""
    data = json.loads(raw.decode("utf-8"))
    if isinstance(data, dict):
        posts = data.get("posts") or data.get("items") or data.get("results") or []
    elif isinstance(data, list):
        posts = data
    else:
        posts = []
    samples = [
        {
            "title": post.get("title"),
            "slug": post.get("slug"),
            "canonical_url": post.get("canonical_url"),
            "post_date": post.get("post_date"),
            "cover_image": post.get("cover_image"),
        }
        for post in posts[:3]
        if isinstance(post, dict)
    ]
    return {"item_count": len(posts), "samples": samples}


def parse_html_metadata(raw: bytes) -> dict[str, Any]:
    """Inspect HTML page for RSS links and post anchors."""
    doc = lxml_html.fromstring(raw)
    title_list = doc.xpath("//title/text()")
    rss_links = doc.xpath("//link[@rel='alternate' and contains(@type, 'rss')]/@href")
    post_links = [
        href
        for href in doc.xpath("//a/@href")
        if "/p/" in href
    ][:10]
    return {
        "page_title": title_list[0].strip() if title_list else "",
        "discovered_rss": rss_links,
        "sample_post_links": list(dict.fromkeys(post_links)),
    }


def main() -> int:
    """Run connectivity checks across all target endpoints."""
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "results": [],
    }
    any_ok = False

    for target in TARGETS:
        entry: dict[str, Any] = {
            "source_id": target["source_id"],
            "label": target["label"],
            "url": target["url"],
            "kind": target["kind"],
        }
        try:
            status, final_url, content_type, body = fetch_url(target["url"])
            entry["status"] = status
            entry["final_url"] = final_url
            entry["content_type"] = content_type
            entry["bytes"] = len(body)
            if target["kind"] == "rss":
                entry["parsed"] = parse_rss_sample(body)
            elif target["kind"] == "substack_json":
                entry["parsed"] = parse_substack_json_sample(body)
            else:
                entry["parsed"] = parse_html_metadata(body)
            entry["ok"] = True
            any_ok = True
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, Exception) as exc:
            entry["ok"] = False
            entry["error"] = f"{type(exc).__name__}: {exc}"
        report["results"].append(entry)

    out_path = TMP_DIR / "link_check_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if any_ok else 1


if __name__ == "__main__":
    sys.exit(main())
