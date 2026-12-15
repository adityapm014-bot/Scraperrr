#!/usr/bin/env python3
"""Offline unit & HTTP integration tests for Scraperrr / Glaido."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.env_loader import AppConfig
from tools.normalizer import canonicalize_url, compute_article_id, normalize_raw_item
from tools.scrape_newsletters import run_scrape
from tools.server import create_server
from tools.storage import Storage


def _rfc2822(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")


class TestNormalizerAndScrapers(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)

    def test_url_canonicalization_strips_tracking_params(self) -> None:
        u1 = "https://bensbites.substack.com/p/ai-agents-rise/?utm_source=email&utm_medium=web&ref=rss"
        u2 = "https://bensbites.substack.com/p/ai-agents-rise"
        self.assertEqual(canonicalize_url(u1), canonicalize_url(u2))
        self.assertEqual(compute_article_id(canonicalize_url(u1)), compute_article_id(canonicalize_url(u2)))
        self.assertEqual(canonicalize_url("javascript:alert(1)"), "")

    def test_24h_filtering_and_per_source_rss_parsing(self) -> None:
        fresh_dt = self.now - timedelta(hours=3)
        stale_dt = self.now - timedelta(hours=30)

        bens_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
          <channel>
            <title>Ben's Bites</title>
            <item>
              <title>New Agentic Coding Workflows</title>
              <link>https://bensbites.substack.com/p/agentic-workflows?utm_source=rss</link>
              <guid>bb-1</guid>
              <pubDate>{_rfc2822(fresh_dt)}</pubDate>
              <description><![CDATA[<p>Autonomous coding agents launched today.</p><img src="https://example.com/pixel?open=1" width="1" height="1"/><img src="https://cdn.example.com/cover.png"/>]]></description>
            </item>
            <item>
              <title>Old Digest From Two Days Ago</title>
              <link>https://bensbites.substack.com/p/old-digest</link>
              <guid>bb-old</guid>
              <pubDate>{_rfc2822(stale_dt)}</pubDate>
              <description>Too old for 24h filter.</description>
            </item>
          </channel>
        </rss>""".encode("utf-8")

        rundown_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <title>The AI Rundown</title>
            <item>
              <title>Open Source Reasoning Models Drop</title>
              <link>https://www.therundown.ai/p/open-source-reasoning?r=abc123</link>
              <guid>ar-1</guid>
              <pubDate>{_rfc2822(fresh_dt)}</pubDate>
              <description>Open weights LLM benchmark breakthrough.</description>
            </item>
          </channel>
        </rss>""".encode("utf-8")

        def mock_fetcher(url: str) -> bytes:
            if "bensbites.substack.com/feed" in url:
                return bens_rss
            if "rss.beehiiv.com" in url:
                return rundown_rss
            raise RuntimeError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmp:
            res = run_scrape(
                window_hours=24,
                fetcher=mock_fetcher,
                only_within_window=True,
                now_utc=self.now,
                tmp_dir=Path(tmp),
            )
            self.assertEqual(len(res["articles"]), 2)
            titles = {a["title"] for a in res["articles"]}
            self.assertIn("New Agentic Coding Workflows", titles)
            self.assertIn("Open Source Reasoning Models Drop", titles)
            self.assertNotIn("Old Digest From Two Days Ago", titles)
            self.assertTrue((Path(tmp) / "last_raw_scrape.json").is_file())

            bb_article = next(a for a in res["articles"] if a["source_id"] == "bens_bites")
            self.assertEqual(bb_article["url"], "https://bensbites.substack.com/p/agentic-workflows")
            self.assertEqual(bb_article["image_url"], "https://cdn.example.com/cover.png")
            self.assertIn("Agents", bb_article["tags"])

    def test_fallback_substack_json_and_partial_error_isolation(self) -> None:
        fresh_iso = (self.now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        substack_json = json.dumps(
            {
                "posts": [
                    {
                        "id": 42,
                        "slug": "fallback-issue",
                        "title": "Substack JSON Fallback Issue",
                        "canonical_url": "https://bensbites.substack.com/p/fallback-issue",
                        "post_date": fresh_iso,
                        "subtitle": "Fetched via Substack archive API fallback.",
                        "publishedBylines": [{"name": "Ben Tossell"}],
                    }
                ]
            }
        ).encode("utf-8")

        def partial_fetcher(url: str) -> bytes:
            if "bensbites.substack.com/feed" in url:
                raise TimeoutError("RSS timed out")
            if "api/v1/archive" in url:
                return substack_json
            raise OSError("AI Rundown unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            res = run_scrape(
                window_hours=24,
                fetcher=partial_fetcher,
                only_within_window=True,
                now_utc=self.now,
                tmp_dir=Path(tmp),
            )
            self.assertEqual(res["sources"]["bens_bites"]["status"], "ok")
            self.assertEqual(res["sources"]["ai_rundown"]["status"], "error")
            self.assertEqual(len(res["articles"]), 1)
            self.assertEqual(res["articles"][0]["author"], "Ben Tossell")

    def test_beehiiv_html_archive_discovery_fallback(self) -> None:
        fresh_dt = self.now - timedelta(hours=1)
        html_bytes = b"""<html><head><title>The Rundown</title></head><body>
          <a href="/p/beehiiv-card-story"><h3>Beehiiv HTML Card Story</h3><time datetime="2026-12-15T11:00:00Z"></time></a>
        </body></html>"""

        def html_fallback_fetcher(url: str) -> bytes:
            if "rss.beehiiv.com" in url:
                raise OSError("RSS unavailable")
            if "therundown.ai" in url:
                return html_bytes
            raise OSError("Ben's Bites unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            res = run_scrape(
                window_hours=24,
                fetcher=html_fallback_fetcher,
                only_within_window=True,
                now_utc=self.now,
                tmp_dir=Path(tmp),
            )
            self.assertEqual(res["sources"]["ai_rundown"]["status"], "ok")
            self.assertEqual(len(res["articles"]), 1)
            self.assertEqual(res["articles"][0]["title"], "Beehiiv HTML Card Story")
            self.assertEqual(res["articles"][0]["url"], "https://www.therundown.ai/p/beehiiv-card-story")


class TestStorageAndHttpApi(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 15, 14, 0, 0, tzinfo=timezone.utc)

    def test_quiet_noop_and_bookmark_persistence_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            store = Storage(db_path)

            art = normalize_raw_item(
                {
                    "source_id": "bens_bites",
                    "source_name": "Ben's Bites",
                    "source_type": "newsletter_substack",
                    "feed_url": "https://bensbites.substack.com/feed",
                    "raw_guid": "g-1",
                    "raw_title": "Persisted Issue",
                    "raw_url": "https://bensbites.substack.com/p/persisted",
                    "raw_published_at": (self.now - timedelta(hours=1)).isoformat(),
                    "raw_summary_html": "<p>Summary text</p>",
                },
                window_hours=24,
                now_utc=self.now,
            )

            scrape_payload = {
                "ran_at": self.now.isoformat().replace("+00:00", "Z"),
                "sources": {
                    "bens_bites": {"status": "ok", "fetched_count": 1, "within_24h_count": 1},
                    "ai_rundown": {"status": "ok", "fetched_count": 0, "within_24h_count": 0},
                },
                "articles": [art],
            }

            p1 = store.ingest_scrape_result(scrape_payload, window_hours=24, now_utc=self.now)
            self.assertEqual(p1["last_run"]["status"], "new_articles")
            self.assertEqual(p1["last_run"]["new_articles_count"], 1)
            self.assertEqual(len(p1["articles"]), 1)

            # Second run with same article -> quiet no-op
            later = self.now + timedelta(hours=2)
            scrape_payload_2 = {**scrape_payload, "ran_at": later.isoformat().replace("+00:00", "Z")}
            p2 = store.ingest_scrape_result(scrape_payload_2, window_hours=24, now_utc=later)
            self.assertEqual(p2["last_run"]["status"], "no_new_articles")
            self.assertEqual(p2["last_run"]["new_articles_count"], 0)
            self.assertFalse(p2["articles"][0]["is_new_in_last_run"])

            # Save article and simulate server restart via new Storage instance
            saved = store.toggle_save(art["id"], now_utc=later)
            self.assertTrue(saved["is_saved"])

            reopened_store = Storage(db_path)
            p3 = reopened_store.get_dashboard_payload(window_hours=24, now_utc=later)
            self.assertEqual(len(p3["articles"]), 1)
            self.assertTrue(p3["articles"][0]["is_saved"])
            self.assertEqual(len(p3["saved_articles"]), 1)

    def test_http_server_endpoints_and_refresh_persistence(self) -> None:
        fresh_dt = datetime.now(timezone.utc) - timedelta(hours=2)
        rss_bytes = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Feed</title>
        <item>
          <title>HTTP Test Newsletter</title>
          <link>https://www.therundown.ai/p/http-test</link>
          <pubDate>{_rfc2822(fresh_dt)}</pubDate>
          <description>Testing full HTTP API roundtrip.</description>
        </item>
        </channel></rss>""".encode("utf-8")

        def mock_fetcher(url: str) -> bytes:
            if "rss.beehiiv.com" in url or "bensbites.substack.com/feed" in url:
                return rss_bytes
            raise RuntimeError("unused")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = AppConfig(
                host="127.0.0.1",
                port=0,
                window_hours=24,
                db_path=tmp_path / "api_test.db",
                tmp_dir=tmp_path / "tmp",
                web_dir=ROOT_DIR / "web",
            )
            server, _ = create_server(cfg, db_path=cfg.db_path, fetcher=mock_fetcher)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()

            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/") as resp:
                    html_body = resp.read().decode("utf-8")
                    self.assertEqual(resp.status, 200)
                    self.assertIn("Glaido", html_body)

                with urllib.request.urlopen(f"{base}/assets/glaido-logo-dark.png") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertGreater(len(resp.read()), 1000)

                req = urllib.request.Request(f"{base}/api/scrape", method="POST", data=b"")
                with urllib.request.urlopen(req) as resp:
                    scraped = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(scraped["last_run"]["status"], "new_articles")
                    self.assertEqual(len(scraped["articles"]), 1)
                    art_id = scraped["articles"][0]["id"]

                save_req = urllib.request.Request(
                    f"{base}/api/articles/{art_id}/save",
                    method="POST",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(save_req) as resp:
                    save_res = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(save_res["is_saved"])

                # Simulate page refresh -> GET /api/dashboard
                with urllib.request.urlopen(f"{base}/api/dashboard") as resp:
                    refreshed = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(refreshed["articles"]), 1)
                    self.assertTrue(refreshed["articles"][0]["is_saved"])

                # Ensure path traversal is rejected
                with self.assertRaises(urllib.error.HTTPError) as ctx_err:
                    urllib.request.urlopen(f"{base}/../.env")
                self.assertEqual(ctx_err.exception.code, 404)
                ctx_err.exception.close()
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
