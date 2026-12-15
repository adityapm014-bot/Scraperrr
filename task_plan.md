# Task Plan — B.L.A.S.T. Execution Roadmap

**Project Directory:** `/run/media/adityapm/New Volume/Aditya/Coding/Antigravity Stuff/Scraperrr`  
**Current Phase:** Phase 3–4 Complete (Local Build & Offline Tests Verified) → Ready for User Live Network Verification & Phase 5

---

## 🟢 Protocol 0: Initialization
- [x] Inspect workspace state and local runtimes
- [x] Create `task_plan.md`, `findings.md`, `progress.md`, `gemini.md`, `claude.md`
- [x] Halt execution prior to writing any scripts in `tools/`

---

## 🏗️ Phase 1: B — Blueprint (Vision & Logic)
- [x] **Discovery:** Extracted all 5 Discovery answers from user screenshots
- [x] **Research:** Investigated Ben's Bites (Substack RSS/archive), The AI Rundown (Beehiiv RSS/archive), Reddit RSS/JSON constraints, and GitHub scraper/aggregator architectures (`findings.md`)
- [x] **Data-First Rule:** Defined `RawSourceItem`, `ArticleRecord`, `SavedArticleRecord`, and `DashboardPayload` JSON schemas in `gemini.md`
- [x] **Blueprint Approval Gate:** Approved by user alongside `Designguidelines/` (Glaido branding + dark bento dashboard layout)

---

## ⚡ Phase 2: L — Link (Connectivity)
- [x] Create `.env.example` and `.env` local configuration defaults
- [x] Write `tools/link_check.py` handshake script for Ben's Bites & The AI Rundown
- [x] **Verified via `.tmp/link_check_report.json` (run locally by user 2026-12-15):**
  - `https://bensbites.substack.com/feed` → HTTP `200` (redirected to `https://www.bensbites.com/feed`, 20 items)
  - `https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml` → HTTP `200` (20 items)
  - Caught and fixed dict-wrapper handling in `parse_substack_archive_json` & `parse_substack_json_sample` after `/api/v1/archive` returned HTTP `200` with a JSON object wrapper.

---

## ⚙️ Phase 3: A — Architect (3-Layer A.N.T. Build)
- [x] **Layer 1 (`architecture/`):**
  - `architecture/newsletter_scraper_sop.md`
  - `architecture/storage_and_dashboard_sop.md`
- [x] **Layer 3 (`tools/`):**
  - `tools/env_loader.py` — `.env` configuration loader
  - `tools/normalizer.py` — URL canonicalization, SHA-256 IDs, HTML cleaning, UTC 24h filter, keyword tags
  - `tools/scrape_newsletters.py` — Ben's Bites & The AI Rundown scrapers (RSS + Substack JSON / Beehiiv HTML fallbacks)
  - `tools/storage.py` — Deterministic SQLite store (`data/scraperrr.db`) with bookmarks, brought-forward retention, quiet no-op status, and Supabase-ready tables
  - `tools/server.py` — Local HTTP API + static file server + 24-hour background scheduler
- [x] **Offline Verification (`tests/test_scraperrr.py`):** 6/6 unit & HTTP integration tests passing with zero warnings

---

## ✨ Phase 4: S — Stylize (Refinement & UI)
- [x] Generated dark-mode Glaido brand assets (`web/assets/glaido-logo-dark.png`, `web/assets/glaido-icon.png`) from `Designguidelines/Glaido logo.png`
- [x] Built Glaido Bento Dashboard (`web/index.html`, `web/styles.css`, `web/app.js`) implementing `Designguidelines/branding` (`#BFF549`, `#09A1AF`/`#00A1AF`, `#000000`, `Inter`) and `Designguidelines/DesignInspo.png` layout
- [ ] **Pending User Visual Review:** Live browser inspection via Chrome DevTools could not connect (`DevToolsActivePort` not found because Chrome remote debugging is not active)

---

## 🛰️ Phase 5: T — Trigger (Deployment & Later Integrations)
- [ ] Run `python3 tools/link_check.py` in networked shell to confirm live feeds
- [ ] Connect **Supabase** cloud database (replace/sync local SQLite adapter with Supabase client using identical schema)
- [ ] Optionally add **Reddit** source adapter (throttled RSS or OAuth)
- [ ] Finalize production cloud deployment & cron/systemd trigger
