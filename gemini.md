# Project Constitution (`gemini.md`)

> **`gemini.md` is law.** Update this file only when a schema changes, a rule is added, or architecture is modified.

---

## 1. Project Identity & North Star
- **Project Name:** Scraperrr
- **North Star:** Collect the latest AI newsletter/community articles from the last 24 hours (starting with **Ben's Bites** and **The AI Rundown**, with **Reddit** optional/later) and present them in a gorgeous, interactive dashboard where users can view new articles, save/bookmark favorites, and retain all saved and brought-forward articles across page refreshes.
- **Source of Truth:**
  - **Phase 1–4 (Current):** Originates from live newsletter websites/feeds online and persists locally within the website's backend datastore (`data/` or SQLite/JSON state) so page refreshes preserve all brought-forward and saved articles.
  - **Later Phase (Deferred per user):** Cloud migration to **Supabase** (`articles`, `saved_articles`, `scrape_runs` tables).
- **Integrations:**
  - **Immediate:** Direct online scraping of **Ben's Bites** (Substack feed/archive) and **The AI Rundown** (Beehiiv RSS/archive). No API keys required.
  - **Deferred / Later:** **Supabase** (cloud DB persistence) and **Reddit** (subject to unauthenticated `.rss` global throttling or OAuth credentials).
- **Delivery Target:** Interactive local web dashboard UI served alongside a deterministic Python scraper & persistence backend, running on a 24-hour freshness cadence.

---

## 2. Data Schemas (Data-First Rule)
> Status: **CONFIRMED** — Blueprint and Design Guidelines approved by user on 2026-12-15.

### 2.1 Raw Input Schema (`RawSourceItem`)
Produced by Layer 3 source scrapers in `tools/` before normalization:
```json
{
  "source_id": "bens_bites | ai_rundown | reddit",
  "source_name": "string (e.g., \"Ben's Bites\", \"The AI Rundown\")",
  "source_type": "newsletter_substack | newsletter_beehiiv | reddit_rss",
  "feed_url": "string (URL fetched)",
  "raw_guid": "string (RSS <guid>, Substack post id, or canonical link)",
  "raw_title": "string",
  "raw_url": "string (original URL prior to UTM stripping)",
  "raw_published_at": "string (RFC 2822 or ISO 8601 timestamp)",
  "raw_author": "string | null",
  "raw_summary_html": "string | null",
  "raw_content_html": "string | null",
  "raw_image_url": "string | null",
  "fetched_at": "string (UTC ISO 8601 timestamp)"
}
```

### 2.2 Normalized Article Schema (`ArticleRecord` — Supabase `articles` compatible)
Canonical persisted entity stored by the website Source of Truth:
```json
{
  "id": "string (deterministic SHA-256 hex digest of canonical URL)",
  "source_id": "bens_bites | ai_rundown | reddit",
  "source_name": "string",
  "source_category": "newsletter | community",
  "title": "string",
  "summary": "string (cleaned plain-text summary, max 320 chars)",
  "content_excerpt": "string | null (cleaned readable bullets/excerpt for modal/drawer)",
  "url": "string (canonical HTTPS URL without tracking query params)",
  "image_url": "string | null",
  "author": "string | null",
  "tags": ["string"],
  "published_at": "string (UTC ISO 8601)",
  "first_seen_at": "string (UTC ISO 8601)",
  "last_seen_at": "string (UTC ISO 8601)",
  "is_within_24h": true,
  "is_new_in_last_run": true
}
```

### 2.3 Saved Bookmark Schema (`SavedArticleRecord` — Supabase `saved_articles` compatible)
```json
{
  "article_id": "string (foreign key -> ArticleRecord.id)",
  "saved_at": "string (UTC ISO 8601)"
}
```

### 2.4 Dashboard Delivery Payload (`DashboardPayload`)
Served by the website backend to the dashboard UI and persisted across browser refreshes:
```json
{
  "schema_version": "1.0.0",
  "generated_at": "string (UTC ISO 8601)",
  "window_hours": 24,
  "last_run": {
    "run_id": "string (e.g., \"20261215T101500Z\")",
    "ran_at": "string (UTC ISO 8601)",
    "next_run_due_at": "string (UTC ISO 8601)",
    "has_new_articles": true,
    "new_articles_count": 2,
    "status": "new_articles | no_new_articles | partial_error | error",
    "sources": {
      "bens_bites": {
        "status": "ok | error",
        "fetched_count": 10,
        "within_24h_count": 1,
        "new_count": 1,
        "error": null
      },
      "ai_rundown": {
        "status": "ok | error",
        "fetched_count": 10,
        "within_24h_count": 1,
        "new_count": 1,
        "error": null
      }
    }
  },
  "articles": [
    {
      "id": "sha256...",
      "source_id": "bens_bites",
      "source_name": "Ben's Bites",
      "source_category": "newsletter",
      "title": "Example Issue Title",
      "summary": "Concise cleaned excerpt...",
      "content_excerpt": "Optional structured highlights...",
      "url": "https://bensbites.substack.com/p/example",
      "image_url": null,
      "author": "Ben Tossell",
      "tags": ["AI", "Newsletter"],
      "published_at": "2026-12-15T06:00:00Z",
      "first_seen_at": "2026-12-15T10:15:00Z",
      "last_seen_at": "2026-12-15T10:15:00Z",
      "is_within_24h": true,
      "is_new_in_last_run": true,
      "is_saved": true,
      "saved_at": "2026-12-15T10:20:00Z"
    }
  ]
}
```

---

## 3. Behavioral Rules
1. **Deterministic Freshness (24-Hour Window):** Only surface items published within the trailing 24 hours as `Latest (24h)` / new arrivals. Older fetched items may remain in historical/brought-forward view only if previously ingested, never flagged as new.
2. **New-Only Notification / Quiet No-Op Rule:** Every 24-hour cycle checks for newly discovered canonical URLs/IDs. If new articles exist, flag and show them. If no new articles exist (`new_articles_count == 0`), record the check quietly ("No new articles") without duplicating or re-promoting old articles.
3. **Refresh Persistence Invariant:** Both **saved/bookmarked articles** and **all previously brought-forward articles** MUST survive full browser refreshes (persisted server-side in local website storage now; Supabase later).
4. **Sequential Scope Discipline:** Build and verify the online newsletter scraper + local website Source of Truth + interactive dashboard first. Defer **Supabase** integration (and optional Reddit expansion unless requested immediately) until explicitly triggered.
5. **Polite & Resilient Scraping:** Use realistic User-Agent headers, explicit request timeouts, graceful per-source error isolation (one source failing must not crash the other), and zero authentication bypasses.
6. **UI/UX Standard:** Dashboard design must be gorgeous, responsive, readable, interactive (filtering, search, save toggle, article preview, manual & 24h auto-refresh status), and cleanly styled.

---

## 4. Architectural Invariants (A.N.T. 3-Layer System)
1. **Layer 1 — Architecture (`architecture/`):** Technical SOPs in Markdown defining goals, inputs, tool logic, and edge cases. **Golden Rule:** Update the SOP *before* updating code when logic changes.
2. **Layer 2 — Navigation:** Decision/orchestration layer routing data deterministically between SOPs and Layer 3 Tools.
3. **Layer 3 — Tools (`tools/`):** Atomic, testable Python scripts. Secrets live in `.env` (for future Supabase/Reddit keys). Ephemeral/intermediate artifacts live in `.tmp/`. Persistent local website data lives in a dedicated local store (`data/scraperrr.db` or `data/state.json`) designed for 1:1 Supabase migration.
4. **Self-Annealing Loop:** On failure: Analyze stack trace/error -> Patch script in `tools/` -> Verify fix -> Update corresponding SOP in `architecture/` with the new learning.
5. **Deliverables vs. Intermediates:** Local `.tmp/` files are ephemeral. Persistent payloads live in the website datastore (`data/`) now and Supabase later.

---

## 5. Design & Branding Guidelines (Glaido — `Designguidelines/`)
- **Brand Identity:** **Glaido** (`Designguidelines/Glaido logo.png`, adapted cleanly for dark canvas without white box backing).
- **Color Tokens (`Designguidelines/branding` + `DesignInspo.png`):**
  - Primary Accent (CTA / Active Nav Pill / Saved Highlight): `#BFF549` (text on primary: `#000000`)
  - Secondary Accent / Links: `#09A1AF` / `#00A1AF`
  - Canvas Background: `#000000` (with `#0C0D10` / `#13151A` elevated bento card surfaces and `1px solid rgba(255,255,255,0.08)` borders)
  - Text on Dark Surfaces: `#FFFFFF` primary, `#9CA3AF` muted metadata; `#000000` on `#BFF549` primary surfaces.
- **Typography:** `Inter, 'Inter Fallback', system-ui, 'Helvetica Neue', Helvetica, Arial, sans-serif` (display hero metric tokens scaling up to 96px/48px, crisp readable dashboard card typography).
- **Layout Grammar (`DesignInspo.png`):**
  - Top bar: Glaido logo (left), floating pill navigation (`Dashboard`, `Latest 24h`, `Saved`, `Sources`, `Activity` — active pill `#BFF549` with `#000000` text), action icon cluster (right: Sync Now, 24h Status, Refresh/Help).
  - Asymmetric Bento Grid: Hero metric card (24h New Articles / Total), Source Ingestion Chart card (line + bar breakdown), Recent Arrivals / Timeline rail, Interactive News Feed (left Sources/Filters sub-rail + right rich article cards with Save toggle & preview drawer), and 24h Freshness / Source Health radial gauge.

---

## 6. Maintenance Log
- **2026-12-15 (Protocol 0):** Initialized `gemini.md` and halted before writing `tools/`.
- **2026-12-15 (Phase 1 Draft):** Defined Discovery rules, Input/Output JSON Schemas (`RawSourceItem`, `ArticleRecord`, `SavedArticleRecord`, `DashboardPayload`), and behavioral invariants awaiting user confirmation.
- **2026-12-15 (Blueprint Approved + Branding Added):** Added Glaido branding & `DesignInspo.png` bento layout rules; unlocked Phase 2 (Link).
- **2026-12-15 (Phase 3–4 Local Build):** Authored `architecture/` SOPs, built `tools/` (`env_loader.py`, `normalizer.py`, `scrape_newsletters.py`, `storage.py`, `server.py`), generated dark-mode Glaido logo assets, built `web/` dashboard UI, and verified 6/6 tests in `tests/test_scraperrr.py`. Live network handshake (`tools/link_check.py`) and live Chrome DevTools visual inspection remain blocked in this environment.
