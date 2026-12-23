"""Unit and offline integration tests for Role 2 (API & Integration Lead)."""

from __future__ import annotations

import csv
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import requests
import yaml

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from run_api_integration_stage import (
    _build_articles_for_fetch,
    _load_wikipedia_films,
    run_stage,
)
from src.api_pageviews import (
    build_date_pages,
    build_identifying_headers,
    fetch_pageviews_for_articles,
    fetch_with_retries,
    parse_pageviews_raw,
    resolve_wikipedia_redirects,
)
from src.integration import (
    aggregate_wikidata_to_film_level,
    make_merge_match_figure,
    merge_films_with_pageviews,
    merge_wikipedia_and_wikidata,
    write_integration_report,
)


class TestApiPageviews(unittest.TestCase):
    def test_identifying_headers_include_contact(self) -> None:
        headers = build_identifying_headers("EgyptianCinemaCourseProject/1.0")
        self.assertIn("User-Agent", headers)
        self.assertIn("http", headers["User-Agent"])

    def test_build_date_pages_splits_years(self) -> None:
        pages = build_date_pages("20150701", "20261201", years_per_page=4)
        self.assertEqual(
            pages,
            [
                ("2015070100", "2018123100"),
                ("2019010100", "2022123100"),
                ("2023010100", "2026120100"),
            ],
        )

    def test_fetch_with_retries_handles_429_and_recovers(self) -> None:
        session = MagicMock(spec=requests.Session)
        resp_429 = MagicMock(status_code=429, headers={"Retry-After": "0"})
        resp_200 = MagicMock(status_code=200)
        resp_200.json.return_value = {"items": [{"timestamp": "2024010100", "views": 120}]}
        session.get.side_effect = [resp_429, resp_200]

        with patch("src.api_pageviews.time.sleep", return_value=None):
            status, payload = fetch_with_retries(
                session, "https://example.org/test", timeout=5.0, max_retries=3, backoff_factor=1.0
            )
        self.assertEqual(status, 200)
        self.assertEqual(payload["items"][0]["views"], 120)
        self.assertEqual(session.get.call_count, 2)

    def test_fetch_with_retries_handles_404_without_retrying(self) -> None:
        session = MagicMock(spec=requests.Session)
        resp_404 = MagicMock(status_code=404)
        session.get.return_value = resp_404

        status, payload = fetch_with_retries(session, "https://example.org/missing", max_retries=5)
        self.assertEqual(status, 404)
        self.assertIsNone(payload)
        self.assertEqual(session.get.call_count, 1)

    def test_fetch_with_retries_handles_timeout(self) -> None:
        session = MagicMock(spec=requests.Session)
        resp_200 = MagicMock(status_code=200)
        resp_200.json.return_value = {"items": []}
        session.get.side_effect = [requests.exceptions.Timeout("timed out"), resp_200]

        with patch("src.api_pageviews.time.sleep", return_value=None):
            status, payload = fetch_with_retries(session, "https://example.org/slow", max_retries=2, backoff_factor=1.0)
        self.assertEqual(status, 200)
        self.assertEqual(session.get.call_count, 2)

    def test_parse_skips_retrieval_month_and_normalizes_missing_article_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp) / "raw"
            raw_dir.mkdir()
            (raw_dir / "pageviews_test.json").write_text(
                json.dumps({
                    "records": [{
                        "film_id": "Q1",
                        "article_title": "A Film",
                        "status": "missing_article",
                        "retrieved_at_utc": "2026-12-23T10:51:42Z",
                        "items": [
                            {"timestamp": "2026110100", "views": 100},
                            {"timestamp": "2026120100", "views": 999},
                        ],
                    }],
                }),
                encoding="utf-8",
            )
            parsed = parse_pageviews_raw(raw_dir)
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed.iloc[0]["year_month"], "2026-11")
            self.assertEqual(parsed.iloc[0]["status"], "ok")

    def test_fetch_404_then_200_does_not_remain_missing_article(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp) / "raw"
            cfg = {
                "paths": {"raw_folder": str(raw_dir), "manifest_file": str(raw_dir / "MANIFEST.csv")},
                "pageviews_api": {
                    "start_date": "20220101",
                    "end_date": "20241201",
                    "years_per_page": 2,
                    "rate_limit_seconds": 0,
                },
            }
            articles = pd.DataFrame([{"film_id": "Q1", "article_title": "A Film"}])
            session = MagicMock(spec=requests.Session)
            session.headers = {}
            redir_resp = MagicMock(status_code=200)
            redir_resp.json.return_value = {"query": {"pages": [{"title": "A Film"}]}}
            not_found = MagicMock(status_code=404)
            found = MagicMock(status_code=200)
            found.json.return_value = {"items": [{"timestamp": "2024110100", "views": 42}]}
            session.get.side_effect = [redir_resp, not_found, found]

            raw_json = fetch_pageviews_for_articles(articles, cfg, session=session)
            data = json.loads(raw_json.read_text(encoding="utf-8"))
            self.assertEqual(data["records"][0]["status"], "ok")

    def test_resolve_redirects_and_missing(self) -> None:
        session = MagicMock(spec=requests.Session)
        resp = MagicMock(status_code=200)
        resp.json.return_value = {
            "query": {
                "redirects": [{"from": "Al-Kit Kat", "to": "Kit Kat (film)"}],
                "pages": [
                    {"title": "Kit Kat (film)"},
                    {"title": "Nonexistent Film", "missing": True},
                ],
            }
        }
        session.get.return_value = resp

        res = resolve_wikipedia_redirects(session, ["Al-Kit Kat", "Nonexistent Film"], rate_limit_seconds=0)
        self.assertTrue(res["Al-Kit Kat"]["was_redirected"])
        self.assertEqual(res["Al-Kit Kat"]["resolved_title"], "Kit Kat (film)")
        self.assertTrue(res["Al-Kit Kat"]["exists"])
        self.assertFalse(res["Nonexistent Film"]["exists"])

    def test_fetch_and_offline_parse_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_dir = tmp_path / "data" / "raw"
            manifest = raw_dir / "MANIFEST.csv"
            cfg = {
                "paths": {"raw_folder": str(raw_dir), "manifest_file": str(manifest)},
                "pageviews_api": {
                    "start_date": "20240101",
                    "end_date": "20241201",
                    "years_per_page": 2,
                    "rate_limit_seconds": 0,
                },
            }
            articles = pd.DataFrame(
                [
                    {"film_id": "Q1", "article_title": "Kit Kat (film)"},
                    {"film_id": "Q2", "article_title": "Missing Film"},
                ]
            )

            session = MagicMock(spec=requests.Session)
            session.headers = {}

            redir_resp = MagicMock(status_code=200)
            redir_resp.json.return_value = {
                "query": {
                    "pages": [
                        {"title": "Kit Kat (film)"},
                        {"title": "Missing Film", "missing": True},
                    ]
                }
            }
            pv_resp = MagicMock(status_code=200)
            pv_resp.json.return_value = {
                "items": [
                    {"timestamp": "2024010100", "views": 500},
                    {"timestamp": "2024020100", "views": 650},
                ]
            }
            session.get.side_effect = [redir_resp, pv_resp]

            raw_json = fetch_pageviews_for_articles(articles, cfg, session=session)
            self.assertTrue(raw_json.exists())
            self.assertTrue(manifest.exists())

            with manifest.open("r", encoding="utf-8") as f:
                manifest_rows = list(csv.DictReader(f))
            self.assertEqual(len(manifest_rows), 1)
            self.assertEqual(manifest_rows[0]["rows"], "2")

            parsed_df = parse_pageviews_raw(raw_dir, output_csv=tmp_path / "data" / "final" / "page_views.csv")
            self.assertEqual(len(parsed_df), 3)
            q2_status = parsed_df.loc[parsed_df["film_id"] == "Q2", "status"].iloc[0]
            self.assertEqual(q2_status, "missing_article")


class TestIntegrationAndRunner(unittest.TestCase):
    def test_prefers_films_cleaned_over_wikipedia_cleaned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            interim = root / "data" / "interim"
            interim.mkdir(parents=True)
            cleaned = interim / "films_cleaned.csv"
            wiki_cleaned = interim / "wikipedia_films_cleaned.csv"
            pd.DataFrame([{"title_en": "Correct File", "release_year": "1991"}]).to_csv(cleaned, index=False)
            pd.DataFrame([{"title_en": "Wrong File", "release_year": "1991"}]).to_csv(wiki_cleaned, index=False)

            cfg = {
                "paths": {
                    "cleaned_data_file": str(cleaned),
                    "wikipedia_cleaned_file": str(wiki_cleaned),
                }
            }
            loaded = _load_wikipedia_films(cfg)
            self.assertEqual(loaded["title_en"].iloc[0], "Correct File")

    def test_build_articles_uses_real_film_id_and_flexible_title_col(self) -> None:
        merged_main = pd.DataFrame(
            [
                {"film_id": "Q101", "title_en": "Kit Kat", "release_year": "1991"},
                {"film_id": "UNMATCHED_WIKI_0", "title_en": "Orphan Film", "release_year": "1995"},
            ]
        )
        wd_films = pd.DataFrame([{"film_id": "Q101", "wikidata_title": "Kit Kat"}])
        articles = _build_articles_for_fetch(merged_main, wd_films)
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles.loc[0, "film_id"], "Q101")
        self.assertEqual(articles.loc[0, "article_title"], "Kit Kat")

    def test_wikidata_aggregation_and_merges(self) -> None:
        wd_raw = pd.DataFrame(
            [
                {
                    "film": "http://www.wikidata.org/entity/Q101",
                    "filmLabel": "Kit Kat",
                    "releaseDate": "1991-01-01T00:00:00Z",
                    "genreLabel": "drama film",
                    "directorLabel": "Daoud Abdel Sayed",
                },
                {
                    "film": "http://www.wikidata.org/entity/Q101",
                    "filmLabel": "Kit Kat",
                    "releaseDate": "1991-01-01T00:00:00Z",
                    "genreLabel": "comedy film",
                    "directorLabel": "Daoud Abdel Sayed",
                },
                {
                    "film": "http://www.wikidata.org/entity/Q102",
                    "filmLabel": "Old Film",
                    "releaseDate": "1965-01-01T00:00:00Z",
                    "genreLabel": "drama film",
                    "directorLabel": "Kamal El Sheikh",
                },
                {
                    "film": "http://www.wikidata.org/entity/Q103",
                    "filmLabel": "Terrorism and Kebab",
                    "releaseDate": "1992-06-11T00:00:00Z",
                    "genreLabel": "comedy film",
                    "directorLabel": "Sherif Arafa",
                },
            ]
        )
        wd_1990s = aggregate_wikidata_to_film_level(wd_raw, year_start=1990, year_end=1999)
        self.assertEqual(len(wd_1990s), 2)
        q101 = wd_1990s.loc[wd_1990s["film_id"] == "Q101"].iloc[0]
        self.assertEqual(q101["genre_count"], 2)

        wiki_df = pd.DataFrame(
            [
                {"title_en": "Kit Kat", "release_year": "1991", "article_title": "Kit Kat (film)"},
                {"title_en": "Ice Cream in Gleam", "release_year": "1992", "article_title": "Ice Cream in Gleam"},
            ]
        )
        merged_main, main_audit = merge_wikipedia_and_wikidata(wiki_df, wd_1990s)
        self.assertEqual(main_audit.matched_both, 1)
        self.assertEqual(main_audit.left_only, 1)
        self.assertEqual(main_audit.right_only, 1)
        self.assertEqual(main_audit.actual_cardinality, "one-to-one")

        pv_df = pd.DataFrame(
            [
                {
                    "film_id": "Q101",
                    "article_title": "Kit Kat (film)",
                    "resolved_title": "Kit Kat (film)",
                    "was_redirected": False,
                    "year_month": "2024-01",
                    "views": 400,
                    "status": "ok",
                }
            ]
        )
        integrated, pv_audit = merge_films_with_pageviews(merged_main, pv_df)
        self.assertEqual(pv_audit.matched_both, 1)
        self.assertIn("pageview_status", integrated.columns)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            fig = make_merge_match_figure(main_audit, tmp_p / "fig3.png", title_suffix="1990s")
            rep = write_integration_report([main_audit, pv_audit], integrated, tmp_p / "integration_report.md")
            self.assertTrue(fig.exists() and fig.stat().st_size > 0)
            self.assertTrue(rep.exists())
            self.assertIn("one-to-one", rep.read_text(encoding="utf-8"))

    def test_end_to_end_offline_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data" / "raw").mkdir(parents=True)
            (root / "data" / "interim").mkdir(parents=True)
            (root / "data" / "final").mkdir(parents=True)
            (root / "reports" / "figures").mkdir(parents=True)

            pd.DataFrame(
                [
                    {
                        "film": "http://www.wikidata.org/entity/Q101",
                        "filmLabel": "Kit Kat",
                        "releaseDate": "1991-01-01T00:00:00Z",
                        "genre": "http://www.wikidata.org/entity/Q130232",
                        "genreLabel": "drama film",
                        "director": "http://www.wikidata.org/entity/Q1",
                        "directorLabel": "Daoud Abdel Sayed",
                    }
                ]
            ).to_csv(root / "data" / "raw" / "wikidata_films_2026-12-08.csv", index=False)

            pd.DataFrame(
                [{"title_en": "Kit Kat", "release_year": "1991", "article_title": "Kit Kat (film)"}]
            ).to_csv(root / "data" / "interim" / "films_cleaned.csv", index=False)

            pv_json = {
                "records": [
                    {
                        "film_id": "Q101",
                        "article_title": "Kit Kat (film)",
                        "resolved_title": "Kit Kat (film)",
                        "was_redirected": False,
                        "status": "ok",
                        "retrieved_at_utc": "2026-12-08T12:00:00Z",
                        "items": [{"timestamp": "2024010100", "views": 888}],
                    }
                ]
            }
            (root / "data" / "raw" / "pageviews_2026-12-08.json").write_text(
                json.dumps(pv_json), encoding="utf-8"
            )

            cfg = {
                "paths": {
                    "raw_folder": str(root / "data" / "raw"),
                    "interim_folder": str(root / "data" / "interim"),
                    "final_folder": str(root / "data" / "final"),
                    "figures_folder": str(root / "reports" / "figures"),
                    "manifest_file": str(root / "data" / "raw" / "MANIFEST.csv"),
                    "log_file": str(root / "logs" / "pipeline.log"),
                    "cleaned_data_file": str(root / "data" / "interim" / "films_cleaned.csv"),
                    "integrated_films_file": str(root / "data" / "interim" / "integrated_films.csv"),
                    "pageviews_file": str(root / "data" / "final" / "page_views.csv"),
                    "integration_report": str(root / "reports" / "integration_report.md"),
                },
                "personal_twist": {"label": "1990s", "year_start": 1990, "year_end": 1999},
            }
            cfg_path = root / "config.yaml"
            cfg_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")

            root_logger = logging.getLogger()
            previous_handlers = root_logger.handlers[:]
            try:
                res = run_stage(cfg_path, fetch=False)
                self.assertEqual(res["integrated_rows"], 1)
                self.assertEqual(res["pageviews_rows"], 1)
                self.assertTrue((root / "reports" / "integration_report.md").exists())
                self.assertTrue(
                    (root / "reports" / "figures" / "fig_merge_match_counts.png").exists()
                )
            finally:
                for handler in root_logger.handlers[:]:
                    if handler not in previous_handlers:
                        root_logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()