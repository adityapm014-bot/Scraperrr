# Findings — Research, Discoveries & Constraints

## Workspace & Environment Audit (2026-12-15)
- **Workspace Path:** `/run/media/adityapm/New Volume/Aditya/Coding/Antigravity Stuff/Scraperrr`
- **Initial State:** Empty directory.
- **Local Runtimes Verified:**
  - `Python 3.14.10`
  - `Node v24.20.0`
- **Pre-installed Python Libraries Verified (`python3 -m pip list`):**
  - HTTP / Async: `aiohttp 3.14.3`, `aiofiles 25.1.0`, stdlib `urllib` / `http.server`
  - Parsing / Validation: `lxml 6.1.3`, `defusedxml 0.7.1`, `pydantic 2.14.2`, `orjson 3.13.0`, `python-dateutil 4.0.0`, `tzdata 2026.6`, `Jinja2 3.1.6`
  - Persistence (stdlib): `sqlite3`, `json`
  - Note: No external dependencies are strictly mandatory for RSS/XML/HTML + SQLite + static dashboard serving, though `beautifulsoup4` or a `.venv` can be added if HTML fallback parsing requires it.

---

## Discovery Findings (From User Prompt Screenshots, 2026-12-15)
1. **North Star:** Build a gorgeous, interactive dashboard collecting and displaying the latest articles from the last 24 hours from sources including **Ben's Bites**, **The AI Rundown**, and possibly **Reddit**.
2. **Initial Priority:** Start by going online and building the **newsletter scraper** initially; connect to **Supabase** ("Superbase") later.
3. **Source of Truth:** Exists within the website initially (persisted so page refreshes keep all saved articles and brought-forward data), migrating to **Supabase** later.
4. **Delivery & Cadence Rules:**
   - Runs every **24 hours**.
   - If new articles exist -> show them.
   - If no new articles exist -> ignore/forget about it (do not surface stale repeats as new).
   - Users can **save articles**; after refresh, both saved articles and brought-forward articles must remain intact.
   - Design must be gorgeous, interactive, and visually polished.

---

## External Research — Target Sources & GitHub Patterns

### 1. Ben's Bites (`bensbites.com` / `bensbites.substack.com`)
- **Platform:** Officially hosted on **Substack** (`https://bensbites.substack.com`), with main domain `https://www.bensbites.com` / `bensbites.co`.
- **Available Ingestion Endpoints:**
  - **RSS Feed:** `https://bensbites.substack.com/feed` (and `https://www.bensbites.com/feed`).
  - **Substack Public Archive JSON API (commonly exposed by Substack):** `/api/v1/archive?sort=new&limit=20` and archive HTML page `https://bensbites.substack.com/archive`.
- **Verification Needed in Phase 2 (Link):** Test live HTTP status, redirect target (`bensbites.com` vs `bensbites.substack.com`), XML/JSON fields, and full article link vs digest structure.

### 2. The AI Rundown / The Rundown AI (`therundown.ai`)
- **Platform:** Hosted on **Beehiiv** (`https://www.therundown.ai`).
- **Available Ingestion Endpoints:**
  - **Beehiiv RSS Feed:** `https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml` (discovered via web search; must verify live in Phase 2 Link handshake!).
  - **Archive HTML:** `https://www.therundown.ai` (daily briefings archive).
- **Verification Needed in Phase 2 (Link):** Verify `rss.beehiiv.com/feeds/2R3C6Bt5wj.xml` is active and returns recent 2026 issues, plus check whether `therundown.ai` archive HTML fallback is needed if Beehiiv RSS lacks thumbnails or full summaries.

### 3. Reddit (Optional / Later Scope)
- **Key Constraint Discovered:**
  - Unauthenticated `.json` endpoints (`reddit.com/r/.../.json`) now broadly return **403 Forbidden** / Cloudflare blocks without OAuth credentials.
  - `.rss` feeds exist (`https://www.reddit.com/r/<subreddit>/new/.rss`) but face strict **global IP rate-limits (~1 request/minute)** and `429 Too Many Requests` / network security blocks if queried concurrently or aggressively.
  - **Official API:** Free OAuth tier exists (100 QPM), subject to Reddit's Responsible Builder Policy app approval.
- **Recommendation:** Keep Reddit out of the initial newsletter scraper milestone (matching user's "let's start with the newsletter... build a scraper for that initially") and add Reddit only after newsletter pipeline & dashboard are solid (via throttled `.rss` or OAuth keys).

### 4. GitHub / Open-Source Scraping Patterns Researched
- **`scrape-substack` / Substack `/api/v1/archive` pattern:** Direct JSON API + RSS XML parsing beats brittle CSS selectors and yields clean timestamps, slugs, authors, and summaries.
- **`trafilatura` / `lxml` HTML normalization:** Clean HTML -> plain text / markdown extraction removes newsletter header/footer tracking clutter while stripping UTM query params for canonical deduplication.
- **`ai-news-scraper` / `ai-news-brief` patterns:** Separate deterministic ingestion & deduplication (SHA-256 on canonical URL + SQLite/Postgres storage) from frontend rendering so refresh state and bookmarks remain deterministic and decoupled.

---

## Technical Constraints & Edge Cases to Handle
- **Newsletter Cadence vs 24h Window:** Newsletters typically publish once per weekday (or daily). On weekends or pre-send hours, a 24h run may legitimately find `0` new articles — the UI and scheduler must handle `no_new_articles` gracefully without clearing previously brought-forward or saved articles.
- **Timezone Consistency:** Normalize all `pubDate` (RFC 2822) and ISO timestamps to UTC (`Z`) using `python-dateutil` before computing the 24-hour cutoff.
- **Tracking Query Params:** Substack and Beehiiv links often include `utm_source`, `utm_medium`, `utm_campaign`, `r=...`, etc.; strip tracking query parameters prior to SHA-256 ID hashing so identical articles aren't duplicated.
- **Per-Source Isolation:** If Ben's Bites succeeds and The AI Rundown fails (or vice versa), save successful items and report `partial_error` cleanly per source.
- **Environment Connectivity Gap (2026-12-15):** Outbound DNS/HTTP is blocked inside the sandbox (`[Errno -3] Temporary failure in name resolution`), and unsandboxed execution of `tools/link_check.py` was denied by permission policy. Live endpoint verification for Ben's Bites and The AI Rundown must be executed by the user in a networked environment; all parsing, persistence, and UI behavior are verified locally against deterministic test fixtures.
