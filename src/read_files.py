"""Read local source snapshots for the Egyptian cinema project."""

import json
import re
from io import StringIO
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup


def read_wikidata_csv(csv_path):
    """Read Wikidata values as text and leave release dates unparsed."""
    return pd.read_csv(
        csv_path,
        dtype=str,
        encoding="utf-8",
        parse_dates=False,
    )


def read_html_cache(cache_folder):
    """Read only wikitable tables from saved Wikipedia list pages."""
    cache_folder = Path(cache_folder)
    saved_pages = {}

    html_paths = sorted(cache_folder.glob("*_list_of_egyptian_films_of_*.html"))
    for html_path in sorted(html_paths):
        year_match = re.search(r"_of_(\d{4})\.html$", html_path.name)
        source_year = int(year_match.group(1)) if year_match else None
        with open(html_path, "r", encoding="utf-8") as html_file:
            soup = BeautifulSoup(html_file.read(), "lxml")

        page_tables = []
        for table_tag in soup.find_all("table"):
            classes = table_tag.get("class", [])
            if "wikitable" not in classes:
                continue
            try:
                tables = pd.read_html(StringIO(str(table_tag)), encoding="utf-8")
            except ValueError:
                continue
            for table in tables:
                if isinstance(table.columns, pd.MultiIndex):
                    table.columns = [
                        " ".join(
                            str(part)
                            for part in column
                            if str(part).strip() and str(part).lower() != "nan"
                        ).strip()
                        for column in table.columns.to_flat_index()
                    ]
                table["source_year"] = source_year
                page_tables.append(table)
        if page_tables:
            saved_pages[str(html_path)] = page_tables

    return saved_pages


def read_pageviews_json(json_path):
    """Read one pageviews envelope and return one row per article-month."""
    with open(json_path, "r", encoding="utf-8") as json_file:
        response_data = json.load(json_file)

    records = response_data.get("records", []) if isinstance(response_data, dict) else []
    rows = []
    for record in records:
        if not isinstance(record, dict):
            continue
        base = {
            "film_id": record.get("film_id"),
            "article_title": record.get("article_title"),
            "resolved_title": record.get("resolved_title"),
            "was_redirected": record.get("was_redirected"),
            "status": record.get("status"),
            "retrieved_at_utc": record.get("retrieved_at_utc"),
        }
        items = record.get("items") or []
        if not items:
            rows.append({**base, "timestamp": None, "views": None})
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            rows.append({
                **base,
                "timestamp": item.get("timestamp"),
                "views": item.get("views"),
            })

    return pd.DataFrame(rows)


def combine_tables(table_groups):
    """Combine tables that came from multiple saved HTML pages."""
    combined_tables = []
    for page_tables in table_groups.values():
        for table in page_tables:
            if isinstance(table.columns, pd.MultiIndex):
                table.columns = [
                    " ".join(
                        str(part)
                        for part in column
                        if str(part).strip() and str(part).lower() != "nan"
                    ).strip()
                    for column in table.columns.to_flat_index()
                ]
            combined_tables.append(table)

    if not combined_tables:
        return pd.DataFrame()
    return pd.concat(combined_tables, ignore_index=True, sort=False)


def read_saved_sources(raw_folder, cache_folder):
    """Read available raw source groups from their local folders."""
    raw_folder = Path(raw_folder)
    cache_folder = Path(cache_folder)
    source_data = {}

    # Read all saved Wikipedia pages as tables for the scraping lead.
    cached_html_pages = read_html_cache(cache_folder)
    cached_names = {Path(path).name for path in cached_html_pages}
    html_pages = {
        path: tables
        for path, tables in read_html_cache(raw_folder).items()
        if Path(path).name not in cached_names
    }
    html_pages.update(cached_html_pages)
    if html_pages:
        source_data["scraped_lists"] = combine_tables(html_pages)

    # Read all dated Wikidata CSV snapshots without converting their values.
    wikidata_paths = sorted(raw_folder.glob("wikidata*.csv"))
    wikidata_tables = []
    for wikidata_path in wikidata_paths:
        wikidata_tables.append(read_wikidata_csv(wikidata_path))
    if wikidata_tables:
        source_data["wikidata"] = pd.concat(
            wikidata_tables,
            ignore_index=True,
            sort=False,
        )

    # Read all saved pageviews JSON snapshots.
    pageviews_paths = sorted(raw_folder.glob("pageviews*.json"))
    if pageviews_paths:
        # Dated filenames sort by date, so the last file is the latest snapshot.
        source_data["pageviews"] = read_pageviews_json(pageviews_paths[-1])

    return source_data
