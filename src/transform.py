"""Role 5 - Reshaping and aggregation.

The Wikidata export has one row per film x date x genre x director.
It is reshaped into tidy tables: one row per film, per film-genre and per
film-director. Counts are then made on distinct film IDs.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from src.dates import one_date_per_film, parse_release_dates
from src.integration import extract_wikidata_qid
from src.text_features import map_genre

logger = logging.getLogger(__name__)


def load_wikidata_rows(cfg: dict) -> pd.DataFrame:
    """Read the newest Wikidata snapshot and add IDs and parsed dates."""
    files = sorted(Path(cfg["paths"]["raw_folder"]).glob("wikidata_films_*.csv"))
    if not files:
        raise FileNotFoundError("No wikidata_films_*.csv in the raw folder")
    raw = pd.read_csv(files[-1], dtype=str, encoding="utf-8")
    raw["film_id"] = raw["film"].map(extract_wikidata_qid)
    settings = cfg.get("transform", {})
    min_year = int(settings.get("min_year", 1895))
    max_year = int(settings.get("max_year", 2026))
    dates = parse_release_dates(raw["releaseDate"], min_year, max_year)
    return pd.concat([raw, dates], axis=1)


def film_table(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per film."""
    titles = rows.drop_duplicates("film_id")[["film_id", "filmLabel"]]
    titles = titles.rename(columns={"filmLabel": "title"})
    return titles.merge(one_date_per_film(rows), on="film_id", validate="one_to_one")


# Wikidata labels that the text stage's fixed list does not recognise by itself.
EXTRA_GENRES = {
    "biographical film": "biography",
    "melodrama": "drama",
    "suspense film": "thriller",
    "science fiction film": "sci-fi",
    "animated film": "animation",
}


def film_genre_table(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per film and genre; genre words are mapped to the fixed list."""
    if "genreLabel" not in rows.columns:
        return pd.DataFrame(columns=["film_id", "genre", "genreLabel"])
    pairs = rows[["film_id", "genreLabel"]].dropna().drop_duplicates()
    if pairs.empty:
        return pd.DataFrame(columns=["film_id", "genre", "genreLabel"])
    # Labels with no entry in the fixed list are grouped as "other".
    pairs = pairs.assign(genre=pairs["genreLabel"].map(
        lambda g: map_genre(EXTRA_GENRES.get(g, g))[0] or ["other"]))
    pairs = pairs.explode("genre")[["film_id", "genre", "genreLabel"]]
    return pairs.drop_duplicates(["film_id", "genre"]).reset_index(drop=True)


def film_director_table(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per film and director, keyed by the director's Wikidata ID."""
    if not {"film_id", "director", "directorLabel"}.issubset(rows.columns):
        return pd.DataFrame(columns=["film_id", "director_id", "director_name"])
    pairs = rows[["film_id", "director", "directorLabel"]].dropna(subset=["director"])
    pairs = pairs.assign(director_id=pairs["director"].map(extract_wikidata_qid))
    pairs = pairs.rename(columns={"directorLabel": "director_name"})
    return pairs[["film_id", "director_id", "director_name"]].drop_duplicates(
        ["film_id", "director_id"]
    ).reset_index(drop=True)


def films_per_decade(films: pd.DataFrame) -> pd.DataFrame:
    """Distinct films per decade; films with no year are not counted."""
    dated = films.dropna(subset=["release_year"])
    decade = (dated["release_year"] // 10 * 10).rename("decade")
    return dated.groupby(decade)["film_id"].nunique().rename("films").reset_index()


def films_per_decade_genre(films: pd.DataFrame, genres: pd.DataFrame) -> pd.DataFrame:
    """A film with 3 genres counts once in each of those 3 genres."""
    if genres.empty:
        return pd.DataFrame(columns=["decade", "genre", "films"])
    joined = genres.merge(films[["film_id", "release_year"]], on="film_id", validate="many_to_one")
    joined = joined.dropna(subset=["release_year"])
    joined["decade"] = joined["release_year"] // 10 * 10
    return joined.groupby(["decade", "genre"])["film_id"].nunique().rename("films").reset_index()


def top_directors(directors: pd.DataFrame, n: int) -> pd.DataFrame:
    if directors.empty:
        return pd.DataFrame(columns=["director_id", "director_name", "films"])
    counts = directors.groupby(["director_id", "director_name"])["film_id"].nunique()
    counts = counts.rename("films").reset_index()
    return counts.sort_values(["films", "director_name"], ascending=[False, True]).head(n)


def build_tables(cfg: dict) -> dict[str, pd.DataFrame]:
    """Build all tables and save them in the interim and rejected folders."""
    rows = load_wikidata_rows(cfg)
    interim = Path(cfg["paths"]["interim_folder"])
    rejected_dir = Path(cfg["paths"]["rejected_folder"])
    interim.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    invalid = rows[rows["date_error"].notna()]
    invalid = invalid[["film_id", "filmLabel", "releaseDate", "date_error"]].drop_duplicates()
    invalid = invalid.rename(columns={"date_error": "reject_reason"})
    invalid.to_csv(rejected_dir / "invalid_dates.csv", index=False)

    films = film_table(rows)
    genres = film_genre_table(rows)
    directors = film_director_table(rows)
    top_n_directors = int(cfg.get("transform", {}).get("top_n_directors", 10))
    tables = {
        "films_dated": films,
        "film_genre": genres,
        "film_director": directors,
        "films_per_decade": films_per_decade(films),
        "films_per_decade_genre": films_per_decade_genre(films, genres),
        "top_directors": top_directors(directors, top_n_directors),
    }
    for name, table in tables.items():
        table.to_csv(interim / f"{name}.csv", index=False)
        logger.info("Wrote %s.csv rows=%d", name, len(table))

    logger.info(
        "Wikidata rows=%d films=%d invalid_dates=%d films_without_year=%d",
        len(rows), len(films), len(invalid), int(films["release_year"].isna().sum()),
    )
    tables["wikidata_rows"] = rows
    tables["invalid_dates"] = invalid
    return tables
