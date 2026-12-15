"""Deterministic SQLite persistence for articles, bookmarks, and 24h scrape runs."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.normalizer import is_timestamp_within_window, parse_utc_timestamp, to_iso_utc

SCHEMA_VERSION = "1.0.0"


class Storage:
    """Local Website Source-of-Truth persistence layer (Supabase-ready schema)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    source_category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    content_excerpt TEXT,
                    url TEXT NOT NULL UNIQUE,
                    image_url TEXT,
                    author TEXT,
                    tags_json TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    is_new_in_last_run INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_articles_published_at
                    ON articles(published_at DESC);

                CREATE TABLE IF NOT EXISTS saved_articles (
                    article_id TEXT PRIMARY KEY REFERENCES articles(id) ON DELETE CASCADE,
                    saved_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scrape_runs (
                    run_id TEXT PRIMARY KEY,
                    ran_at TEXT NOT NULL,
                    next_run_due_at TEXT NOT NULL,
                    has_new_articles INTEGER NOT NULL,
                    new_articles_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    sources_json TEXT NOT NULL
                );
                """
            )

    def ingest_scrape_result(
        self,
        scrape_result: dict[str, Any],
        window_hours: int = 24,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Upsert scraped articles, track truly new additions, and log the run."""
        ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        ran_at_iso = scrape_result.get("ran_at") or to_iso_utc(ref_now)
        ran_dt = parse_utc_timestamp(ran_at_iso, fallback=ref_now)
        run_id = ran_dt.strftime("%Y%m%dT%H%M%S%fZ")
        next_due_iso = to_iso_utc(ran_dt + timedelta(hours=window_hours))

        sources_meta: dict[str, Any] = json.loads(json.dumps(scrape_result.get("sources") or {}))
        for src in sources_meta.values():
            src["new_count"] = 0

        new_count = 0
        with self._connect() as conn:
            conn.execute("UPDATE articles SET is_new_in_last_run = 0")

            for article in scrape_result.get("articles") or []:
                existing = conn.execute(
                    "SELECT id, image_url, content_excerpt FROM articles WHERE id = ?",
                    (article["id"],),
                ).fetchone()

                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO articles (
                            id, source_id, source_name, source_category,
                            title, summary, content_excerpt, url,
                            image_url, author, tags_json,
                            published_at, first_seen_at, last_seen_at,
                            is_new_in_last_run
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (
                            article["id"],
                            article["source_id"],
                            article["source_name"],
                            article["source_category"],
                            article["title"],
                            article["summary"],
                            article.get("content_excerpt"),
                            article["url"],
                            article.get("image_url"),
                            article.get("author"),
                            json.dumps(article.get("tags") or []),
                            article["published_at"],
                            ran_at_iso,
                            ran_at_iso,
                        ),
                    )
                    new_count += 1
                    if article["source_id"] in sources_meta:
                        sources_meta[article["source_id"]]["new_count"] += 1
                else:
                    conn.execute(
                        """
                        UPDATE articles
                        SET last_seen_at = ?,
                            image_url = COALESCE(image_url, ?),
                            content_excerpt = COALESCE(content_excerpt, ?)
                        WHERE id = ?
                        """,
                        (
                            ran_at_iso,
                            article.get("image_url"),
                            article.get("content_excerpt"),
                            article["id"],
                        ),
                    )

            ok_sources = sum(1 for s in sources_meta.values() if s.get("status") == "ok")
            err_sources = sum(1 for s in sources_meta.values() if s.get("status") != "ok")

            if ok_sources == 0 and err_sources > 0:
                run_status = "error"
            elif err_sources > 0:
                run_status = "partial_error"
            elif new_count > 0:
                run_status = "new_articles"
            else:
                run_status = "no_new_articles"

            conn.execute(
                """
                INSERT OR REPLACE INTO scrape_runs (
                    run_id, ran_at, next_run_due_at,
                    has_new_articles, new_articles_count, status, sources_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    ran_at_iso,
                    next_due_iso,
                    1 if new_count > 0 else 0,
                    new_count,
                    run_status,
                    json.dumps(sources_meta),
                ),
            )

        return self.get_dashboard_payload(window_hours=window_hours, now_utc=ref_now)

    def toggle_save(
        self,
        article_id: str,
        saved: bool | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Persist or remove an article bookmark in saved_articles."""
        ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._connect() as conn:
            exists = conn.execute("SELECT id FROM articles WHERE id = ?", (article_id,)).fetchone()
            if exists is None:
                return None

            current = conn.execute(
                "SELECT saved_at FROM saved_articles WHERE article_id = ?",
                (article_id,),
            ).fetchone()
            target_saved = (current is None) if saved is None else bool(saved)

            if target_saved:
                saved_at = current["saved_at"] if current is not None else to_iso_utc(ref_now)
                conn.execute(
                    "INSERT OR REPLACE INTO saved_articles (article_id, saved_at) VALUES (?, ?)",
                    (article_id, saved_at),
                )
                return {"article_id": article_id, "is_saved": True, "saved_at": saved_at}

            conn.execute("DELETE FROM saved_articles WHERE article_id = ?", (article_id,))
            return {"article_id": article_id, "is_saved": False, "saved_at": None}

    def get_last_run(self) -> dict[str, Any] | None:
        """Return metadata for the most recent scrape run, if any."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM scrape_runs ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "ran_at": row["ran_at"],
            "next_run_due_at": row["next_run_due_at"],
            "has_new_articles": bool(row["has_new_articles"]),
            "new_articles_count": row["new_articles_count"],
            "status": row["status"],
            "sources": json.loads(row["sources_json"]),
        }

    def is_run_due(self, now_utc: datetime | None = None) -> bool:
        """Return True when no run exists yet or next_run_due_at has passed."""
        last_run = self.get_last_run()
        if last_run is None:
            return True
        ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        due_dt = parse_utc_timestamp(last_run["next_run_due_at"], fallback=ref_now)
        return ref_now >= due_dt

    def get_dashboard_payload(
        self,
        window_hours: int = 24,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Build the complete DashboardPayload JSON matching gemini.md."""
        ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    a.*,
                    s.saved_at AS saved_at
                FROM articles a
                LEFT JOIN saved_articles s ON s.article_id = a.id
                ORDER BY a.published_at DESC, a.first_seen_at DESC
                """
            ).fetchall()

            saved_rows = conn.execute(
                "SELECT article_id, saved_at FROM saved_articles ORDER BY saved_at DESC"
            ).fetchall()

        articles: list[dict[str, Any]] = []
        for row in rows:
            pub_dt = parse_utc_timestamp(row["published_at"], fallback=ref_now)
            within_24h = is_timestamp_within_window(pub_dt, now_utc=ref_now, window_hours=window_hours)
            articles.append(
                {
                    "id": row["id"],
                    "source_id": row["source_id"],
                    "source_name": row["source_name"],
                    "source_category": row["source_category"],
                    "title": row["title"],
                    "summary": row["summary"],
                    "content_excerpt": row["content_excerpt"],
                    "url": row["url"],
                    "image_url": row["image_url"],
                    "author": row["author"],
                    "tags": json.loads(row["tags_json"]),
                    "published_at": row["published_at"],
                    "first_seen_at": row["first_seen_at"],
                    "last_seen_at": row["last_seen_at"],
                    "is_within_24h": within_24h,
                    "is_new_in_last_run": bool(row["is_new_in_last_run"]),
                    "is_saved": row["saved_at"] is not None,
                    "saved_at": row["saved_at"],
                }
            )

        last_run = self.get_last_run()
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": to_iso_utc(ref_now),
            "window_hours": window_hours,
            "last_run": last_run,
            "articles": articles,
            "saved_articles": [
                {"article_id": r["article_id"], "saved_at": r["saved_at"]}
                for r in saved_rows
            ],
        }
