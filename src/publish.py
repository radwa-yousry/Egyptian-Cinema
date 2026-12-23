"""Role 6 — Final dataset publishing and data dictionary generation.

Builds the published deliverables in ``data/final/`` strictly from saved
interim/raw outputs (offline, no network calls):
  - data/final/films.csv
  - data/final/film_person.csv
  - data/final/page_views.csv
  - data/final/title_match_review.csv
  - data/final/data_dictionary.csv
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.text_features import normalize_arabic, split_names

logger = logging.getLogger("egyptian_cinema.publish")

PAGEVIEW_COLUMNS = [
    "film_id",
    "article_title",
    "resolved_title",
    "was_redirected",
    "year_month",
    "timestamp_utc",
    "views",
    "status",
    "retrieved_at_utc",
]

COLUMN_DESCRIPTIONS: dict[tuple[str, str], str] = {
    # films.csv
    ("films.csv", "film_id"): "Unique Wikidata entity identifier (Q-ID) for the film.",
    ("films.csv", "title"): "Primary film title from Wikidata (filmLabel).",
    ("films.csv", "release_date_utc"): "Earliest valid release date normalized to UTC ISO-8601 format.",
    ("films.csv", "release_year"): "Four-digit release year extracted from release_date_utc (nullable integer).",
    ("films.csv", "decade"): "Release decade (e.g., 1980, 1990) derived from release_year.",
    ("films.csv", "date_precision"): "Precision of release_date_utc: 'day', 'year', or 'unknown'.",
    ("films.csv", "genres"): "Pipe-separated canonical genre names mapped to the fixed genre vocabulary.",
    ("films.csv", "genre_count"): "Number of distinct canonical genres associated with the film.",
    ("films.csv", "directors"): "Pipe-separated director names from Wikidata.",
    ("films.csv", "director_count"): "Number of distinct directors associated with the film.",
    ("films.csv", "wiki_matched"): "Boolean flag indicating whether the film matched a scraped Wikipedia list row.",
    ("films.csv", "wiki_row_id"): "Source row identifier from the scraped Wikipedia table (if matched).",
    ("films.csv", "wiki_title"): "Film title as listed on the Wikipedia year page (if matched).",
    ("films.csv", "article_title"): "Linked English Wikipedia article title used for Pageviews API queries.",
    ("films.csv", "total_pageviews"): "Sum of monthly Wikipedia page views across available months (nullable).",
    ("films.csv", "pageview_months"): "Number of monthly page-view observations recorded for the film.",
    ("films.csv", "pageview_status"): "Page-view coverage status or explicit reason when views are absent.",
    # film_person.csv
    ("film_person.csv", "film_id"): "Foreign key referencing films.csv (Wikidata Q-ID).",
    ("film_person.csv", "person_id"): "Wikidata Q-ID for the person when available (directors from Wikidata).",
    ("film_person.csv", "person_name"): "Person's display name (director or cast member).",
    ("film_person.csv", "person_name_norm"): "Normalized name (Arabic/punctuation normalized) for matching.",
    ("film_person.csv", "role"): "Person's role on the film: 'director' or 'cast'.",
    ("film_person.csv", "source"): "Originating source for the link: 'wikidata' or 'wikipedia'.",
    # page_views.csv
    ("page_views.csv", "film_id"): "Foreign key referencing films.csv (Wikidata Q-ID).",
    ("page_views.csv", "article_title"): "Queried English Wikipedia article title.",
    ("page_views.csv", "resolved_title"): "Final article title after following Wikipedia redirects.",
    ("page_views.csv", "was_redirected"): "Whether the article title redirected to another page.",
    ("page_views.csv", "year_month"): "Calendar month of the page-view count in YYYY-MM format (UTC).",
    ("page_views.csv", "timestamp_utc"): "Wikimedia Pageviews API timestamp in YYYYMMDD00 UTC format.",
    ("page_views.csv", "views"): "Monthly page-view count returned by the Wikimedia Pageviews API.",
    ("page_views.csv", "status"): "Record status (e.g., 'ok', 'not_found_404', 'missing_article_title', 'pending_api_snapshot').",
    ("page_views.csv", "retrieved_at_utc"): "UTC timestamp when the page-view record or status row was produced.",
    # title_match_review.csv
    ("title_match_review.csv", "wiki_row_id"): "Unique identifier of the scraped Wikipedia list row.",
    ("title_match_review.csv", "wiki_title"): "Raw film title from the Wikipedia list table.",
    ("title_match_review.csv", "article_title"): "Linked Wikipedia article title, if present.",
    ("title_match_review.csv", "release_year"): "Release year from the Wikipedia list page.",
    ("title_match_review.csv", "candidate_film_id"): "Top-scoring Wikidata candidate Q-ID within the same year.",
    ("title_match_review.csv", "film_id"): "Accepted Wikidata Q-ID (blank unless match_status is 'accepted').",
    ("title_match_review.csv", "best_wikidata_title"): "Wikidata title of the top-scoring candidate.",
    ("title_match_review.csv", "best_score"): "Title similarity score (0–100) of the top candidate.",
    ("title_match_review.csv", "runner_up_title"): "Wikidata title of the second-best candidate.",
    ("title_match_review.csv", "runner_up_score"): "Title similarity score (0–100) of the second-best candidate.",
    ("title_match_review.csv", "score_margin"): "Difference between best_score and runner_up_score.",
    ("title_match_review.csv", "candidate_directors"): "Director(s) of the top Wikidata candidate for manual review context.",
    ("title_match_review.csv", "candidate_genres"): "Genre(s) of the top Wikidata candidate for manual review context.",
    ("title_match_review.csv", "candidate_count"): "Number of same-year Wikidata candidates evaluated.",
    ("title_match_review.csv", "match_status"): "Fuzzy-matching decision: 'accepted', 'review', or 'unmatched'.",
    ("title_match_review.csv", "decision_reason"): "Human-readable explanation for the match_status decision.",
}


def _resolve(project_root: Path, relative_path: str) -> Path:
    path = Path(relative_path)
    return path if path.is_absolute() else project_root / path


def _load_or_build_pageviews(
    pageviews_path: Path,
    accepted_matches: pd.DataFrame,
) -> pd.DataFrame:
    """Use existing page_views.csv if populated, ensuring every matched film has views or a reason."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _status_row_for_match(row: pd.Series) -> dict[str, Any]:
        article = "" if pd.isna(row.get("article_title")) else str(row.get("article_title")).strip()
        status = "pending_api_snapshot" if article else "missing_article_title"
        return {
            "film_id": row["film_id"],
            "article_title": article,
            "resolved_title": "",
            "was_redirected": False,
            "year_month": "",
            "timestamp_utc": "",
            "views": pd.NA,
            "status": status,
            "retrieved_at_utc": now_utc,
        }

    if pageviews_path.exists():
        existing = pd.read_csv(
            pageviews_path,
            dtype={"film_id": str, "timestamp_utc": str},
            encoding="utf-8",
        )
        if not existing.empty and set(PAGEVIEW_COLUMNS).issubset(existing.columns):
            has_real_views = pd.to_numeric(existing["views"], errors="coerce").notna().any()
            if has_real_views:
                # Map article_title -> Wikidata Q-ID if fetched rows used a non-Q-ID placeholder
                if not accepted_matches.empty and "article_title" in accepted_matches.columns:
                    title_to_qid = (
                        accepted_matches.dropna(subset=["film_id", "article_title"])
                        .assign(_t=lambda d: d["article_title"].astype(str).str.strip())
                        .query("_t != ''")
                        .drop_duplicates("_t")
                        .set_index("_t")["film_id"]
                        .astype(str)
                        .to_dict()
                    )
                    fid_series = existing["film_id"].astype("string").str.strip()
                    needs_qid = fid_series.isna() | ~fid_series.str.fullmatch(r"Q\d+")
                    if needs_qid.any():
                        mapped = existing.loc[needs_qid, "article_title"].astype(str).str.strip().map(title_to_qid)
                        existing.loc[needs_qid & mapped.notna(), "film_id"] = mapped[mapped.notna()]

                existing_ids = set(existing["film_id"].dropna().astype(str).str.strip())
                missing_rows = [
                    _status_row_for_match(row)
                    for _, row in accepted_matches.iterrows()
                    if str(row["film_id"]).strip() not in existing_ids
                ]
                if missing_rows:
                    missing_df = pd.DataFrame(missing_rows, columns=PAGEVIEW_COLUMNS)
                    combined = pd.concat([existing[PAGEVIEW_COLUMNS], missing_df], ignore_index=True)
                    combined.to_csv(pageviews_path, index=False, encoding="utf-8")
                    logger.info(
                        "Using populated page_views.csv (%d rows) + appended %d explicit status rows for unmatched/no-article films.",
                        len(existing),
                        len(missing_rows),
                    )
                    return combined
                logger.info("Using existing populated page_views.csv (%d rows).", len(existing))
                return existing

    status_rows = [_status_row_for_match(row) for _, row in accepted_matches.iterrows()]
    pv_df = pd.DataFrame(status_rows, columns=PAGEVIEW_COLUMNS)
    pageviews_path.parent.mkdir(parents=True, exist_ok=True)
    pv_df.to_csv(pageviews_path, index=False, encoding="utf-8")
    logger.info(
        "Wrote schema-valid page_views.csv with %d explicit status rows (offline mode without API snapshot).",
        len(pv_df),
    )
    return pv_df


def _build_film_person_table(
    film_director_df: pd.DataFrame,
    wiki_cleaned_df: pd.DataFrame | None,
    accepted_matches: pd.DataFrame,
) -> pd.DataFrame:
    """Combine Wikidata directors and Wikipedia cast (for matched films) into one tidy link table."""
    director_rows = film_director_df.copy()
    director_rows["person_id"] = director_rows["director_id"].astype("string")
    director_rows["person_name"] = director_rows["director_name"].astype("string").str.strip()
    director_rows["person_name_norm"] = director_rows["person_name"].map(normalize_arabic)
    director_rows["role"] = "director"
    director_rows["source"] = "wikidata"
    director_out = director_rows[
        ["film_id", "person_id", "person_name", "person_name_norm", "role", "source"]
    ].dropna(subset=["film_id", "person_name"])
    director_out = director_out[director_out["person_name"].str.len() > 0]

    cast_records: list[dict[str, Any]] = []
    if (
        wiki_cleaned_df is not None
        and not wiki_cleaned_df.empty
        and not accepted_matches.empty
        and "cast_raw" in wiki_cleaned_df.columns
    ):
        id_map = (
            accepted_matches[["wiki_row_id", "film_id"]]
            .dropna()
            .drop_duplicates("wiki_row_id")
            .set_index("wiki_row_id")["film_id"]
            .to_dict()
        )
        key_col = "wiki_row_id" if "wiki_row_id" in wiki_cleaned_df.columns else "row_uid"
        for _, row in wiki_cleaned_df.iterrows():
            fid = id_map.get(str(row.get(key_col, "")))
            if not fid:
                continue
            names, _ = split_names(row.get("cast_raw", ""))
            for name in names:
                cleaned_name = str(name).strip()
                if not cleaned_name:
                    continue
                cast_records.append(
                    {
                        "film_id": fid,
                        "person_id": "",
                        "person_name": cleaned_name,
                        "person_name_norm": normalize_arabic(cleaned_name),
                        "role": "cast",
                        "source": "wikipedia",
                    }
                )

    cast_out = pd.DataFrame(
        cast_records,
        columns=["film_id", "person_id", "person_name", "person_name_norm", "role", "source"],
    )
    combined = pd.concat([director_out, cast_out], ignore_index=True)
    combined = combined.drop_duplicates(
        subset=["film_id", "role", "person_name_norm"]
    ).reset_index(drop=True)
    return combined


def _build_films_table(
    films_dated: pd.DataFrame,
    film_genre: pd.DataFrame,
    film_director: pd.DataFrame,
    accepted_matches: pd.DataFrame,
    pageviews_df: pd.DataFrame,
) -> pd.DataFrame:
    """Assemble the final one-row-per-film published dataset."""
    films = films_dated.copy()
    films["release_year"] = pd.to_numeric(films["release_year"], errors="coerce").astype("Int64")
    films["decade"] = (films["release_year"] // 10 * 10).astype("Int64")

    # Aggregate genres per film
    if not film_genre.empty:
        genre_agg = (
            film_genre.groupby("film_id")["genre"]
            .agg(
                genres=lambda s: " | ".join(sorted(set(s.dropna().astype(str)))),
                genre_count=lambda s: int(s.dropna().nunique()),
            )
            .reset_index()
        )
    else:
        genre_agg = pd.DataFrame(columns=["film_id", "genres", "genre_count"])

    # Aggregate directors per film
    if not film_director.empty:
        dir_agg = (
            film_director.groupby("film_id")["director_name"]
            .agg(
                directors=lambda s: " | ".join(sorted(set(s.dropna().astype(str)))),
                director_count=lambda s: int(s.dropna().nunique()),
            )
            .reset_index()
        )
    else:
        dir_agg = pd.DataFrame(columns=["film_id", "directors", "director_count"])

    films = films.merge(genre_agg, on="film_id", how="left", validate="one_to_one")
    films = films.merge(dir_agg, on="film_id", how="left", validate="one_to_one")
    films["genres"] = films["genres"].fillna("")
    films["genre_count"] = films["genre_count"].fillna(0).astype(int)
    films["directors"] = films["directors"].fillna("")
    films["director_count"] = films["director_count"].fillna(0).astype(int)

    # Attach accepted Wikipedia matches
    if not accepted_matches.empty:
        match_cols = accepted_matches[
            ["film_id", "wiki_row_id", "wiki_title", "article_title"]
        ].drop_duplicates("film_id")
        films = films.merge(match_cols, on="film_id", how="left", validate="one_to_one")
        films["wiki_matched"] = films["wiki_row_id"].notna()
    else:
        films["wiki_row_id"] = pd.NA
        films["wiki_title"] = pd.NA
        films["article_title"] = pd.NA
        films["wiki_matched"] = False

    # Attach Pageviews summary (or explicit reason)
    if not pageviews_df.empty and "film_id" in pageviews_df.columns:
        pv = pageviews_df.copy()
        pv["views_num"] = pd.to_numeric(pv["views"], errors="coerce")
        pv_agg = (
            pv.groupby("film_id", as_index=False)
            .agg(
                total_pageviews=("views_num", lambda s: s.sum() if s.notna().any() else pd.NA),
                pageview_months=("views_num", lambda s: int(s.notna().sum())),
                pv_status_raw=("status", lambda s: "|".join(sorted(set(s.dropna().astype(str))))),
            )
        )
        films = films.merge(pv_agg, on="film_id", how="left", validate="one_to_one")
    else:
        films["total_pageviews"] = pd.NA
        films["pageview_months"] = 0
        films["pv_status_raw"] = pd.NA

    films["pageview_months"] = films["pageview_months"].fillna(0).astype(int)
    films["total_pageviews"] = pd.to_numeric(films["total_pageviews"], errors="coerce").astype("Int64")

    def _resolve_pv_status(row: pd.Series) -> str:
        if not bool(row["wiki_matched"]):
            return "not_applicable_unmatched"
        if pd.notna(row["total_pageviews"]) and int(row["pageview_months"]) > 0:
            return "ok"
        raw_status = "" if pd.isna(row.get("pv_status_raw")) else str(row.get("pv_status_raw")).strip()
        if raw_status:
            return raw_status
        article = "" if pd.isna(row.get("article_title")) else str(row.get("article_title")).strip()
        return "pending_api_snapshot" if article else "missing_article_title"

    films["pageview_status"] = films.apply(_resolve_pv_status, axis=1)
    films = films.drop(columns=["pv_status_raw"], errors="ignore")

    ordered_cols = [
        "film_id",
        "title",
        "release_date_utc",
        "release_year",
        "decade",
        "date_precision",
        "genres",
        "genre_count",
        "directors",
        "director_count",
        "wiki_matched",
        "wiki_row_id",
        "wiki_title",
        "article_title",
        "total_pageviews",
        "pageview_months",
        "pageview_status",
    ]
    return films[ordered_cols].sort_values("film_id").reset_index(drop=True)


def build_data_dictionary(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Create a column-level data dictionary across all published CSV tables."""
    rows = []
    for table_name, df in tables.items():
        for col in df.columns:
            non_null = df[col].dropna()
            non_empty = non_null[non_null.astype(str).str.strip() != ""]
            example = str(non_empty.iloc[0]) if not non_empty.empty else ""
            if len(example) > 80:
                example = example[:77] + "..."
            rows.append(
                {
                    "table": table_name,
                    "column": col,
                    "dtype": str(df[col].dtype),
                    "nullable": bool(df[col].isna().any() or (df[col].astype(str).str.strip() == "").any()),
                    "description": COLUMN_DESCRIPTIONS.get(
                        (table_name, col),
                        f"Column '{col}' in published table '{table_name}'.",
                    ),
                    "example_value": example,
                }
            )
    return pd.DataFrame(rows)


def publish_final_dataset(cfg: dict[str, Any], project_root: Path) -> dict[str, Any]:
    """Build and save all Role 6 published deliverables under ``data/final/``."""
    paths = cfg["paths"]
    interim_dir = _resolve(project_root, paths["interim_folder"])
    final_dir = _resolve(project_root, paths["final_folder"])
    final_dir.mkdir(parents=True, exist_ok=True)

    films_dated = pd.read_csv(interim_dir / "films_dated.csv", encoding="utf-8")
    film_genre = pd.read_csv(interim_dir / "film_genre.csv", encoding="utf-8")
    film_director = pd.read_csv(interim_dir / "film_director.csv", encoding="utf-8")

    review_in = _resolve(project_root, paths["title_match_review_file"])
    review_df = pd.read_csv(review_in, dtype=str, encoding="utf-8") if review_in.exists() else pd.DataFrame()
    accepted_matches = (
        review_df[review_df["match_status"].eq("accepted")].copy()
        if not review_df.empty and "match_status" in review_df.columns
        else pd.DataFrame()
    )

    wiki_cleaned_path = _resolve(project_root, paths["cleaned_data_file"])
    wiki_cleaned_df = (
        pd.read_csv(wiki_cleaned_path, dtype=str, encoding="utf-8")
        if wiki_cleaned_path.exists()
        else None
    )

    pageviews_path = _resolve(project_root, paths["pageviews_file"])
    pageviews_df = _load_or_build_pageviews(pageviews_path, accepted_matches)

    films_final = _build_films_table(
        films_dated=films_dated,
        film_genre=film_genre,
        film_director=film_director,
        accepted_matches=accepted_matches,
        pageviews_df=pageviews_df,
    )
    film_person_final = _build_film_person_table(
        film_director_df=film_director,
        wiki_cleaned_df=wiki_cleaned_df,
        accepted_matches=accepted_matches,
    )

    films_out = _resolve(project_root, paths.get("final_films_file", "data/final/films.csv"))
    film_person_out = _resolve(project_root, paths.get("final_film_person_file", "data/final/film_person.csv"))
    review_out = _resolve(project_root, paths.get("final_title_match_review_file", "data/final/title_match_review.csv"))
    dict_out = _resolve(project_root, paths.get("data_dictionary_file", "data/final/data_dictionary.csv"))

    films_final.to_csv(films_out, index=False, encoding="utf-8")
    film_person_final.to_csv(film_person_out, index=False, encoding="utf-8")
    review_df.to_csv(review_out, index=False, encoding="utf-8")

    data_dict = build_data_dictionary(
        {
            "films.csv": films_final,
            "film_person.csv": film_person_final,
            "page_views.csv": pageviews_df,
            "title_match_review.csv": review_df,
        }
    )
    data_dict.to_csv(dict_out, index=False, encoding="utf-8")

    logger.info(
        "Published final dataset: films=%d, film_person=%d, page_views=%d, review=%d, dict_cols=%d",
        len(films_final),
        len(film_person_final),
        len(pageviews_df),
        len(review_df),
        len(data_dict),
    )
    return {
        "films": films_final,
        "film_person": film_person_final,
        "page_views": pageviews_df,
        "title_match_review": review_df,
        "data_dictionary": data_dict,
    }


if __name__ == "__main__":
    import yaml

    with (PROJECT_ROOT / "config.yaml").open("r", encoding="utf-8") as _f:
        _cfg = yaml.safe_load(_f) or {}
    _res = publish_final_dataset(_cfg, PROJECT_ROOT)
    print(
        f"Published data/final/: films={len(_res['films'])}, "
        f"film_person={len(_res['film_person'])}, "
        f"page_views={len(_res['page_views'])}, "
        f"title_match_review={len(_res['title_match_review'])}, "
        f"data_dictionary={len(_res['data_dictionary'])} cols"
    )
