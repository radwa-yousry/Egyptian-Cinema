"""Read local source snapshots for the Egyptian cinema project."""

import json
from pathlib import Path

import pandas as pd


def read_wikidata_csv(csv_path):
    """Read Wikidata values as text and leave release dates unparsed."""
    return pd.read_csv(
        csv_path,
        dtype=str,
        encoding="utf-8",
        parse_dates=False,
    )


def read_html_cache(cache_folder):
    """Read saved HTML tables from disk and return them by page filename."""
    cache_folder = Path(cache_folder)
    saved_pages = {}

    # Look only at saved HTML files; this function never makes a request.
    html_paths = list(cache_folder.glob("*.html"))
    html_paths.extend(cache_folder.glob("*.htm"))
    for html_path in sorted(html_paths):
        page_tables = pd.read_html(html_path, encoding="utf-8")
        saved_pages[str(html_path)] = page_tables

    return saved_pages


def read_pageviews_json(json_path):
    """Read a saved pageviews response and return its records as a DataFrame."""
    with open(json_path, "r", encoding="utf-8") as json_file:
        response_data = json.load(json_file)

    # The Wikimedia response normally stores monthly records in its items list.
    if isinstance(response_data, dict) and isinstance(response_data.get("items"), list):
        records = response_data["items"]
    elif isinstance(response_data, list):
        records = response_data
    else:
        records = [response_data]

    return pd.json_normalize(records)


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
    pageviews_tables = []
    for pageviews_path in pageviews_paths:
        pageviews_tables.append(read_pageviews_json(pageviews_path))
    if pageviews_tables:
        source_data["pageviews"] = pd.concat(
            pageviews_tables,
            ignore_index=True,
            sort=False,
        )

    return source_data
