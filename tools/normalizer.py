"""Deterministic normalization utilities for scraped newsletter items."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from dateutil import parser as date_parser
from lxml import html as lxml_html

TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"ref", "source", "mc_cid", "mc_eid", "r", "fbclid", "gclid"}

TAG_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Agents", ("agent", "agents", "agentic", "autonomous", "workflow")),
    ("Models", ("gpt", "claude", "gemini", "llama", "llm", "model", "reasoning", "weights")),
    ("Coding", ("code", "coding", "developer", "ide", "copilot", "github", "python", "sdk")),
    ("Open Source", ("open source", "open-source", "open weights", "hugging face", "apache", "mit")),
    ("Robotics", ("robot", "robotics", "humanoid", "embodied")),
    ("Funding", ("raises", "funding", "valuation", "billion", "million", "acquisition", "ipo")),
    ("Policy", ("regulation", "policy", "copyright", "lawsuit", "safety", "eu ai")),
    ("Tools", ("tool", "tools", "app", "launch", "feature", "browser", "voice", "video")),
)


def canonicalize_url(raw_url: str) -> str:
    """Strip tracking query parameters and normalize HTTP/HTTPS scheme, host, and path."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "https").lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    netloc = parsed.netloc.lower()
    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith(TRACKING_QUERY_PREFIXES) and k.lower() not in TRACKING_QUERY_KEYS
    ]
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((scheme, netloc, path, "", urlencode(filtered_params), ""))


def compute_article_id(canonical_url: str, fallback_key: str = "") -> str:
    """Return deterministic SHA-256 hex digest from canonical URL or fallback key."""
    seed = canonical_url or fallback_key
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def parse_utc_timestamp(raw_ts: str | None, fallback: datetime | None = None) -> datetime:
    """Parse RFC 2822 or ISO 8601 date strings and normalize to UTC datetime."""
    if raw_ts and raw_ts.strip():
        dt = date_parser.parse(raw_ts.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    if fallback is not None:
        return fallback.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def to_iso_utc(dt: datetime) -> str:
    """Format a UTC datetime consistently with trailing Z."""
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _is_tracking_pixel(img_el: Any) -> bool:
    src = (img_el.get("src") or "").lower()
    width = (img_el.get("width") or "").strip()
    height = (img_el.get("height") or "").strip()
    if width in {"0", "1"} or height in {"0", "1"}:
        return True
    return any(token in src for token in ("open?", "track", "pixel", "beacon", "/o/"))


def clean_html_to_text(html_str: str | None) -> tuple[str, str | None, str | None]:
    """Extract plain summary, readable excerpt, and first non-tracking image URL from HTML."""
    if not html_str or not html_str.strip():
        return "", None, None

    try:
        doc = lxml_html.fromstring(f"<div>{html_str}</div>")
    except Exception:
        plain = _collapse_ws(re.sub(r"<[^>]+>", " ", html_str))
        summary = plain[:317] + "..." if len(plain) > 320 else plain
        return summary, plain[:2400] or None, None

    image_url: str | None = None
    for img in doc.xpath(".//img"):
        src = (img.get("src") or "").strip()
        if src.startswith("http") and not _is_tracking_pixel(img):
            image_url = src
            break

    for bad in doc.xpath(".//script | .//style | .//noscript | .//svg | .//button"):
        parent = bad.getparent()
        if parent is not None:
            parent.remove(bad)

    blocks: list[str] = []
    for node in doc.xpath(".//p | .//li | .//h2 | .//h3 | .//blockquote"):
        txt = _collapse_ws(node.text_content())
        if txt and not txt.lower().startswith(("subscribe", "unsubscribe", "view in browser")):
            if node.tag == "li":
                blocks.append(f"• {txt}")
            else:
                blocks.append(txt)

    if not blocks:
        raw_txt = _collapse_ws(doc.text_content())
        if raw_txt:
            blocks = [raw_txt]

    joined = "\n\n".join(dict.fromkeys(blocks))
    plain_flat = _collapse_ws(" ".join(blocks))
    summary = plain_flat[:317] + "..." if len(plain_flat) > 320 else plain_flat
    excerpt = joined[:2400] if joined else None
    return summary, excerpt, image_url


def extract_tags(title: str, summary: str) -> list[str]:
    """Assign deterministic topic tags from title and summary keywords."""
    haystack = f"{title} {summary}".lower()
    tags: list[str] = []
    for tag, keywords in TAG_KEYWORDS:
        if any(re.search(rf"\b{re.escape(kw)}\b", haystack) for kw in keywords):
            tags.append(tag)
        if len(tags) >= 4:
            break
    if not tags:
        tags.append("AI News")
    return tags


def is_timestamp_within_window(
    published_at: datetime,
    now_utc: datetime | None = None,
    window_hours: int = 24,
) -> bool:
    """Return True if published_at falls inside the trailing window (allowing 5m skew)."""
    ref = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    delta = ref - published_at.astimezone(timezone.utc)
    return timedelta(minutes=-5) <= delta <= timedelta(hours=window_hours)


def normalize_raw_item(
    raw: dict[str, Any],
    window_hours: int = 24,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Normalize a RawSourceItem dictionary into an ArticleRecord dictionary."""
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    canonical_url = canonicalize_url(raw.get("raw_url") or "")
    fallback_seed = f"{raw.get('source_id', '')}:{raw.get('raw_guid', '')}"
    article_id = compute_article_id(canonical_url, fallback_seed)

    pub_dt = parse_utc_timestamp(raw.get("raw_published_at"), fallback=ref_now)
    summary_text, excerpt_from_content, content_img = clean_html_to_text(
        raw.get("raw_content_html") or raw.get("raw_summary_html")
    )
    short_summary, _, summary_img = clean_html_to_text(raw.get("raw_summary_html"))
    final_summary = short_summary or summary_text or _collapse_ws(raw.get("raw_title") or "")
    if len(final_summary) > 320:
        final_summary = final_summary[:317] + "..."

    title = _collapse_ws(raw.get("raw_title") or "Untitled Article")
    author = _collapse_ws(raw.get("raw_author") or "") or None
    image_url = raw.get("raw_image_url") or summary_img or content_img
    within_window = is_timestamp_within_window(pub_dt, now_utc=ref_now, window_hours=window_hours)

    now_iso = to_iso_utc(ref_now)
    return {
        "id": article_id,
        "source_id": raw["source_id"],
        "source_name": raw["source_name"],
        "source_category": "newsletter" if "newsletter" in raw.get("source_type", "") else "community",
        "title": title,
        "summary": final_summary,
        "content_excerpt": excerpt_from_content or final_summary,
        "url": canonical_url or raw.get("raw_url") or "",
        "image_url": image_url,
        "author": author,
        "tags": extract_tags(title, final_summary),
        "published_at": to_iso_utc(pub_dt),
        "first_seen_at": now_iso,
        "last_seen_at": now_iso,
        "is_within_24h": within_window,
        "is_new_in_last_run": True,
    }
