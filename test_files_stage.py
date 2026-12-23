import json
from pathlib import Path

import pandas as pd

from run_files_stage import read_manifest_row_totals
from src.read_files import read_html_cache, read_pageviews_json, read_saved_sources


def test_wikitable_filter_and_source_year(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    html_path = cache / "egyptian_list_of_egyptian_films_of_1990.html"
    html_path.write_text(
        """
        <html><body>
        <table class="navbox"><tr><th>Navigation</th></tr><tr><td>Ignore</td></tr></table>
        <table class="wikitable sortable"><tr><th>Title</th></tr>
        <tr><td>Film A</td></tr></table>
        </body></html>
        """,
        encoding="utf-8",
    )

    pages = read_html_cache(cache)

    assert len(pages) == 1
    table = next(iter(pages.values()))[0]
    assert list(table["Title"]) == ["Film A"]
    assert table["source_year"].tolist() == [1990]


def test_pageviews_envelope_uses_latest_snapshot(tmp_path):
    raw_folder = tmp_path / "raw"
    raw_folder.mkdir()

    old_path = raw_folder / "pageviews_2026-01-01.json"
    old_path.write_text(
        json.dumps({
            "records": [
                {
                    "film_id": "Q1",
                    "article_title": "Old snapshot",
                    "resolved_title": "Old snapshot",
                    "was_redirected": False,
                    "status": "ok",
                    "retrieved_at_utc": "2026-01-01T00:00:00Z",
                    "items": [
                        {"timestamp": "2025-01-01", "views": 10},
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )

    new_path = raw_folder / "pageviews_2026-02-01.json"
    new_path.write_text(
        json.dumps({
            "records": [{
                "film_id": "Q1",
                "article_title": "New snapshot",
                "resolved_title": "New snapshot",
                "was_redirected": False,
                "status": "ok",
                "retrieved_at_utc": "2026-02-01T00:00:00Z",
                "items": [
                    {"timestamp": "2025-01-01", "views": 12},
                    {"timestamp": "2025-02-01", "views": 20},
                ],
            }]
        }),
        encoding="utf-8",
    )

    source_data = read_saved_sources(raw_folder, raw_folder / "cache")
    result = source_data["pageviews"]

    assert len(result) == 2
    assert result["resolved_title"].unique().tolist() == ["New snapshot"]
    assert result["views"].tolist() == [12, 20]


def test_pageviews_keep_different_articles_with_missing_film_id(tmp_path):
    json_path = tmp_path / "pageviews_2026-02-01.json"
    json_path.write_text(
        json.dumps({
            "records": [
                {
                    "film_id": None,
                    "article_title": "Article A",
                    "resolved_title": "Article A",
                    "status": "ok",
                    "items": [{"timestamp": "2025-01-01", "views": 5}],
                },
                {
                    "film_id": None,
                    "article_title": "Article B",
                    "resolved_title": "Article B",
                    "status": "ok",
                    "items": [{"timestamp": "2025-01-01", "views": 7}],
                },
            ]
        }),
        encoding="utf-8",
    )

    result = read_pageviews_json(json_path)

    assert len(result) == 2
    assert result["article_title"].tolist() == ["Article A", "Article B"]


def test_pageviews_article_without_items(tmp_path):
    json_path = tmp_path / "pageviews_empty.json"
    json_path.write_text(
        json.dumps({
            "records": [{
                "film_id": "Q2",
                "article_title": None,
                "resolved_title": None,
                "was_redirected": False,
                "status": "missing_article_title",
                "retrieved_at_utc": "2026-02-01T00:00:00Z",
                "items": [],
            }]
        }),
        encoding="utf-8",
    )

    result = read_pageviews_json(json_path)

    assert len(result) == 1
    assert pd.isna(result.loc[0, "views"])
    assert result.loc[0, "status"] == "missing_article_title"


def test_missing_snapshots_do_not_crash(tmp_path):
    raw_folder = tmp_path / "raw"
    raw_folder.mkdir()

    source_data = read_saved_sources(raw_folder, raw_folder / "cache")

    assert "wikipedia" not in source_data
    assert "pageviews" not in source_data
    assert "wikidata" not in source_data


def test_manifest_row_parsing_handles_integer_float_and_empty(tmp_path):
    manifest = tmp_path / "MANIFEST.csv"
    manifest.write_text(
        "file,rows\n"
        "wikidata_films.csv,3840\n"
        "egyptian_list_of_egyptian_films_of_1990.html,39.0\n"
        "pageviews_2026.json,3840.0\n"
        "other.html,\n",
        encoding="utf-8",
    )

    totals = read_manifest_row_totals(manifest)

    assert totals["wikidata"] == 3840
    assert totals["wikipedia"] == 39
    assert totals["pageviews"] == 3840
