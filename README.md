# Glaido Scraperrr — 24h AI Newsletter Intelligence Dashboard

A deterministic, self-healing AI newsletter scraper and interactive dark bento dashboard built with the **B.L.A.S.T.** (Blueprint, Link, Architect, Stylize, Trigger) protocol and **A.N.T.** 3-layer architecture.

## Features

- **24-Hour Freshness Pipeline:** Scrapes **Ben's Bites** (Substack RSS + Archive JSON fallback) and **The AI Rundown** (Beehiiv RSS + HTML archive fallback) with strict UTC 24h filtering and UTM/tracking parameter stripping.
- **Quiet No-Op Cadence:** Runs every 24 hours; newly discovered articles are highlighted immediately, while empty cycles log quietly (`no_new_articles`) without duplicating or clearing existing items.
- **Persistent Source of Truth (`data/scraperrr.db`):** SQLite persistence (Supabase-ready schema) retains all brought-forward articles and saved bookmarks across full browser refreshes and server restarts.
- **Glaido Bento Dashboard (`web/`):** Interactive dark UI (`#000000` canvas, `#BFF549` primary highlights, `#09A1AF` accents, `Inter` typography) featuring 7-day cadence & source mix charts, 24h pipeline health gauge, source/topic filters, slide-over reader drawer, and dedicated `Latest 24h`, `Saved`, `Sources`, and `Activity` views.

## Project Structure

```text
├── architecture/         # Layer 1: Technical SOPs (newsletter_scraper_sop.md, storage_and_dashboard_sop.md)
├── tools/                # Layer 3: Deterministic Python scripts (scraper, normalizer, storage, server)
├── web/                  # Glaido dark bento dashboard UI + dark-mode brand assets
├── tests/                # Unit & HTTP API integration tests
├── Designguidelines/     # Brand colors, typography, logo, and layout inspiration
├── .env.example          # Environment configuration template
├── gemini.md             # Project Constitution & canonical JSON Data Schemas
└── task_plan.md          # B.L.A.S.T. execution roadmap
```

## Quick Start

1. **Install Python dependencies** (Python 3.11+ recommended):
   ```bash
   pip install -r requirements.txt
   ```
2. **Verify live newsletter endpoints:**
   ```bash
   python3 tools/link_check.py
   ```
3. **Start the dashboard & 24-hour scheduler:**
   ```bash
   python3 tools/server.py
   ```
   Open `http://127.0.0.1:8765/` in your browser.
4. **Run tests:**
   ```bash
   python3 -m unittest discover -s tests -v
   ```
