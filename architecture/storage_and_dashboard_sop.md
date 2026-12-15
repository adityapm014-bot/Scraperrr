# SOP 02: Local Persistence, 24h Cadence & Dashboard API

**Layer:** 1 — Architecture (`architecture/storage_and_dashboard_sop.md`)  
**Implementing Tools:** `tools/storage.py`, `tools/server.py`, `web/*`  
**Canonical Schemas:** `ArticleRecord`, `SavedArticleRecord`, `DashboardPayload` in `gemini.md`

---

## 1. Purpose
Provide a deterministic local Website Source of Truth (`data/scraperrr.db`) using SQLite (matching future Supabase relational tables 1:1) and serve an interactive API + Glaido-branded dashboard over HTTP so that:
1. Saved/bookmarked articles persist across full browser refreshes and server restarts.
2. Previously brought-forward articles persist across refreshes.
3. Each 24-hour check surfaces newly discovered articles when present, or records a quiet no-op when zero new articles arrive.

---

## 2. Database Schema (`data/scraperrr.db` — Supabase-Ready)

### Table: `articles`
- `id TEXT PRIMARY KEY` (SHA-256 of canonical URL)
- `source_id TEXT NOT NULL`
- `source_name TEXT NOT NULL`
- `source_category TEXT NOT NULL`
- `title TEXT NOT NULL`
- `summary TEXT NOT NULL`
- `content_excerpt TEXT`
- `url TEXT NOT NULL UNIQUE`
- `image_url TEXT`
- `author TEXT`
- `tags_json TEXT NOT NULL`
- `published_at TEXT NOT NULL` (UTC ISO 8601)
- `first_seen_at TEXT NOT NULL`
- `last_seen_at TEXT NOT NULL`
- `is_new_in_last_run INTEGER NOT NULL DEFAULT 0`

### Table: `saved_articles`
- `article_id TEXT PRIMARY KEY REFERENCES articles(id) ON DELETE CASCADE`
- `saved_at TEXT NOT NULL`

### Table: `scrape_runs`
- `run_id TEXT PRIMARY KEY`
- `ran_at TEXT NOT NULL`
- `next_run_due_at TEXT NOT NULL`
- `has_new_articles INTEGER NOT NULL`
- `new_articles_count INTEGER NOT NULL`
- `status TEXT NOT NULL` (`new_articles | no_new_articles | partial_error | error`)
- `sources_json TEXT NOT NULL`

---

## 3. Deterministic 24-Hour Check & Refresh Rules

1. **Upsert & New-Item Detection:**
   - Only ingest articles where `is_within_24h` is `True` at scrape time (or allow an optional explicit backfill flag during CLI testing).
   - Before writing a run, mark all existing `articles.is_new_in_last_run = 0`.
   - If `article.id` does NOT exist in `articles`, insert it with `first_seen_at = now_utc`, `is_new_in_last_run = 1`, and increment `new_articles_count`.
   - If `article.id` already exists in `articles`, update `last_seen_at = now_utc` (and refreshed summary/image if previously null), keeping `first_seen_at` and `is_new_in_last_run = 0`.
2. **Quiet No-Op Rule ("If there isn't, forget about it"):**
   - If `new_articles_count == 0` and at least one source succeeded, record `status = "no_new_articles"` and `has_new_articles = 0`.
   - The dashboard preserves existing brought-forward and saved articles without showing duplicate alerts or empty placeholder cards over existing items.
3. **Dynamic 24-Hour Flag at Read Time:**
   - When building `DashboardPayload`, compute `is_within_24h = (now_utc - published_at) <= 24h` dynamically against current UTC time so the **Latest (24h)** view never goes stale across refreshes, while **All Brought Forward** and **Saved** retain everything previously fetched/bookmarked.
4. **24-Hour Background Scheduler:**
   - When `tools/server.py` runs, a background daemon checks `last_run.next_run_due_at`. Whenever `now_utc >= next_run_due_at`, it triggers a scrape cycle automatically every 24 hours (`86400s`), with manual trigger support via `POST /api/scrape`.

---

## 4. HTTP API Contract (`tools/server.py`)
- `GET /` → Serves `web/index.html`
- `GET /assets/*`, `GET /styles.css`, `GET /app.js` → Static dashboard assets
- `GET /api/dashboard` → Returns full `DashboardPayload` JSON (`200 OK`)
- `POST /api/scrape` → Triggers immediate scrape cycle and returns updated `DashboardPayload` (`200 OK`)
- `POST /api/articles/{id}/save` → Toggles bookmark state (or sets `{ "saved": true|false }`) in `saved_articles` and returns `{ "article_id", "is_saved", "saved_at" }` (`200 OK`, or `404` if unknown id)
- `GET /api/health` → Health + last run status (`200 OK`)
