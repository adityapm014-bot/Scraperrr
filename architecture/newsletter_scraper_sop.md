# SOP 01: Newsletter Scraper & Normalization Pipeline

**Layer:** 1 — Architecture (`architecture/newsletter_scraper_sop.md`)  
**Implementing Tools:** `tools/normalizer.py`, `tools/scrape_newsletters.py`  
**Canonical Schemas:** `RawSourceItem`, `ArticleRecord` in `gemini.md`

---

## 1. Purpose
Deterministically fetch, parse, normalize, deduplicate, and 24-hour filter articles from AI newsletters online:
- **Ben's Bites** (Substack)
- **The AI Rundown** (Beehiiv)
*(Extensible registry for future sources such as Reddit once enabled in Phase 5.)*

---

## 2. Source Registry & Fallback Strategy

### 2.1 Ben's Bites (`bens_bites`)
1. **Primary Endpoint:** `https://bensbites.substack.com/feed` (Standard RSS 2.0 XML)
2. **Fallback 1:** `https://bensbites.substack.com/api/v1/archive?sort=new&limit=20` (Substack JSON API)
3. **Fallback 2:** `https://www.bensbites.com/feed`

### 2.2 The AI Rundown (`ai_rundown`)
1. **Primary Endpoint:** `https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml` (Beehiiv RSS 2.0 XML)
2. **Fallback 1:** `https://www.therundown.ai/` (Discover `<link rel="alternate" type="application/rss+xml">` or parse post links `/p/...` + JSON-LD / `<time>` metadata)

---

## 3. Deterministic Processing Rules

1. **HTTP Requests:**
   - Send browser-compatible `User-Agent`, `Accept`, and `Accept-Language` headers.
   - Timeout per request: `20s`.
   - Always isolate errors per source: if `bens_bites` fails, still process `ai_rundown` and report `partial_error`.

2. **URL Canonicalization & ID Generation:**
   - Strip query parameters matching `utm_*`, `ref`, `source`, `mc_cid`, `mc_eid`, `r`, `fbclid`, `gclid`.
   - Normalize trailing slash and lowercase scheme/host.
   - Deterministic `id` = `sha256(canonical_url.encode("utf-8")).hexdigest()`.

3. **HTML Cleaning & Summary Extraction:**
   - Parse RSS XML using `defusedxml.ElementTree` (XXE-safe).
   - Strip `<script>`, `<style>`, tracking pixels (`1x1` `<img>`), and subscription boilerplate.
   - Produce `summary` (plain text, whitespace-collapsed, max `320` chars with clean ellipsis) and `content_excerpt` (up to `2400` chars structured readable paragraphs/bullets for the dashboard reader drawer).
   - Extract `image_url` from `<enclosure>`, `<media:content>`, `<media:thumbnail>`, or first non-tracking `<img>` in content HTML.

4. **UTC Timestamp Normalization & 24-Hour Cutoff:**
   - Parse `pubDate` / `dc:date` / Atom `updated` / ISO `post_date` via `python-dateutil.parser.parse`.
   - Default naive datetimes to `UTC`; convert all timestamps to UTC ISO 8601 (`...Z`).
   - Evaluate `is_within_24h = (now_utc - published_at) <= timedelta(hours=window_hours)` (default `window_hours = 24`, allowing slight future clock skew up to 5 minutes).

5. **Tag Extraction (Deterministic Keyword Mapping):**
   - Scan `title + summary` against curated keyword buckets (`Agents`, `Models`, `Open Source`, `Coding`, `Funding`, `Policy`, `Robotics`, `Tools`) plus default `"Newsletter"`.

6. **Intermediate Artifact:**
   - Write raw fetched payloads/items to `.tmp/last_raw_scrape.json` before storage upsert for auditability and self-annealing debugging.

---

## 4. Edge Cases & Self-Annealing Notes
- **Weekend / Pre-Send Empty 24h Window:** A valid RSS feed may return 0 articles published within the last 24 hours. Treat this as a clean `ok` source check with `within_24h_count = 0` and `new_count = 0`, NOT an error.
- **CDATA / Malformed Entities in Feeds:** Fall back to `lxml.etree.XMLParser(recover=True)` only if `defusedxml` rejects malformed HTML entities inside XML feeds (still disabling entity resolution `resolve_entities=False`).
- **Offline / Sandbox Mode:** When outbound DNS/network fails, preserve existing database state untouched and surface explicit per-source error diagnostics in `last_run.sources` (never wipe existing articles or saved items).
