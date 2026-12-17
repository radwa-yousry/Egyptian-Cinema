"""Role 5 - Dates and time zones.

Every date is parsed with an explicit format and stored in UTC.
A missing date is kept as missing; a date that cannot be parsed, or whose
year is outside the configured range, is logged and written to the rejected folder.
"""
from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)

WIKIDATA_FORMAT = "%Y-%m-%dT%H:%M:%SZ"   # e.g. 1964-04-21T00:00:00Z
PAGEVIEW_FORMAT = "%Y%m%d%H"             # e.g. 2024010100


def parse_release_dates(values: pd.Series, min_year: int, max_year: int) -> pd.DataFrame:
    """Return release_date_utc, release_year, date_precision and date_error.

    The saved Wikidata CSV has no precision field, so precision is inferred:
    Wikidata writes a year-only date as 1 January, so 01-01 means "year".
    """
    text = values.astype("string").str.strip().replace("", pd.NA)
    parsed = pd.to_datetime(text, format=WIKIDATA_FORMAT, utc=True, errors="coerce")

    error = pd.Series(pd.NA, index=values.index, dtype="string")
    error[text.notna() & parsed.isna()] = "unparseable_date"
    out_of_range = parsed.notna() & ~parsed.dt.year.between(min_year, max_year)
    error[out_of_range] = "year_out_of_range"
    parsed = parsed.mask(out_of_range)

    precision = pd.Series("unknown", index=values.index, dtype="string")
    precision[parsed.notna()] = "day"
    precision[(parsed.dt.month == 1) & (parsed.dt.day == 1)] = "year"

    return pd.DataFrame({
        "release_date_utc": parsed,
        "release_year": parsed.dt.year.astype("Int64"),
        "date_precision": precision,
        "date_error": error,
    })


def one_date_per_film(rows: pd.DataFrame) -> pd.DataFrame:
    """Pick one date for each film.

    Rule: take the earliest release year; inside that year prefer a full day
    over a year-only date, then the earliest day.
    """
    ranked = rows.assign(rank=rows["date_precision"].map({"day": 0, "year": 1, "unknown": 2}))
    ranked = ranked.sort_values(
        ["film_id", "release_year", "rank", "release_date_utc"], na_position="last"
    )
    columns = ["film_id", "release_date_utc", "release_year", "date_precision"]
    return ranked.drop_duplicates("film_id")[columns].reset_index(drop=True)


def parse_pageview_months(views: pd.DataFrame) -> pd.DataFrame:
    """Add month_utc to the page-view table; rows without a timestamp stay missing."""
    out = views.copy()
    text = out["timestamp_utc"].astype("string").str.replace(r"\.0$", "", regex=True)
    out["month_utc"] = pd.to_datetime(text, format=PAGEVIEW_FORMAT, utc=True, errors="coerce")
    invalid = int((text.notna() & out["month_utc"].isna()).sum())
    if invalid:
        logger.warning("Invalid page-view timestamps: %d", invalid)
    return out
