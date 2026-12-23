"""Runner for Team Role 2 (API and Integration Lead) — Project 11: Egyptian Cinema.

Supports two modes required by the course verification rules:
  1. Offline mode (default): ``python run_api_integration_stage.py --offline``
     Reads only from saved raw snapshots in ``data/raw/`` (no network calls).
  2. Online fetch mode: ``python run_api_integration_stage.py --fetch``
     Fetches Wikimedia Pageviews API (with optional ``--sample 10`` for defense demo),
     saves raw JSON + SHA-256 manifest entry, then runs integration.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from src.api_pageviews import fetch_pageviews_for_articles, parse_pageviews_raw
from src.integration import (
    aggregate_wikidata_to_film_level,
    make_merge_match_figure,
    merge_films_with_pageviews,
    merge_wikipedia_and_wikidata,
    write_integration_report,
)

try:
    from src.raw_snapshot import setup_logging
except ImportError:  # pragma: no cover
    def setup_logging(log_path: Path) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)sZ | %(levelname)s | %(name)s | %(message)s",
            handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
        )


logger = logging.getLogger("egyptian_cinema.role2_runner")


def load_config(config_path: Path | str = "config.yaml") -> dict[str, Any]:
    """Load pipeline configuration from YAML."""
    with Path(config_path).open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _load_latest_wikidata_csv(raw_folder: Path) -> pd.DataFrame:
    """Load the latest ``wikidata*.csv`` file from ``data/raw/``."""
    candidates = sorted(raw_folder.glob("wikidata*.csv"))
    if not candidates:
        raise FileNotFoundError(f"No wikidata*.csv found in {raw_folder}")
    latest = candidates[-1]
    logger.info("Loading Wikidata raw CSV: %s", latest)
    return pd.read_csv(latest, dtype=str, encoding="utf-8")


def _load_wikipedia_films(config: dict[str, Any]) -> pd.DataFrame:
    """Load the team's cleaned films table, prioritizing ``films_cleaned.csv``.

    Fix: previously checked ``wikipedia_films_cleaned.csv`` first, which could
    pick an older/different intermediate file lacking expected columns.
    """
    paths_cfg = config.get("paths", {})
    candidates = [
        Path(paths_cfg.get("cleaned_data_file", "data/interim/films_cleaned.csv")),
        Path(paths_cfg.get("wikipedia_cleaned_file", "data/interim/wikipedia_films_cleaned.csv")),
    ]
    seen: set[Path] = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        if cand.exists():
            logger.info("Loading cleaned films table: %s", cand)
            return pd.read_csv(cand, dtype=str, encoding="utf-8")
    logger.warning(
        "No cleaned film file found (%s); proceeding with empty left table for schema-safe integration.",
        [str(c) for c in candidates],
    )
    return pd.DataFrame(columns=["film_id", "title_en", "release_year", "article_title"])


def _pick_first_present_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first column name in ``candidates`` that exists in ``df``."""
    for col in candidates:
        if col in df.columns:
            return col
    return None


def _build_articles_for_fetch(
    merged_main: pd.DataFrame,
    wikidata_films: pd.DataFrame,
) -> pd.DataFrame:
    """Build ``(film_id, article_title)`` rows for the Wikimedia Pageviews API.

    Fixes:
      - Uses ``merged_main`` (post Wikipedia <-> Wikidata merge) so every matched
        film carries its real Wikidata ``film_id`` (e.g. ``Q101``) instead of a
        fake row index (``0, 1, 2, ...``).
      - Resolves the title column safely across schemas (``article_title``,
        ``wiki_title``, ``title_en``, ``title``, ``wikidata_title``, ``filmLabel``)
        instead of raising ``KeyError: 'title'``.
    """
    title_candidates = [
        "article_title",
        "wiki_title",
        "wikipedia_title",
        "title_en",
        "title",
        "wikidata_title",
        "filmLabel",
    ]
    rows_df = merged_main.copy()

    # Keep only rows that have a real Wikidata film_id (not synthetic UNMATCHED_WIKI_*)
    if "film_id" in rows_df.columns:
        valid_id = (
            rows_df["film_id"].notna()
            & rows_df["film_id"].astype(str).str.strip().ne("")
            & ~rows_df["film_id"].astype(str).str.startswith("UNMATCHED_")
        )
        matched_df = rows_df.loc[valid_id].copy()
    else:
        matched_df = pd.DataFrame()

    if matched_df.empty:
        # Fallback to Wikidata films (still using real Q-IDs, never row indices)
        title_col = _pick_first_present_column(wikidata_films, title_candidates)
        if not title_col or "film_id" not in wikidata_films.columns:
            raise KeyError(
                f"Could not find both 'film_id' and a title column in wikidata_films. "
                f"Available columns: {list(wikidata_films.columns)}"
            )
        articles = wikidata_films[["film_id", title_col]].rename(columns={title_col: "article_title"})
    else:
        title_col = _pick_first_present_column(matched_df, title_candidates)
        if not title_col:
            raise KeyError(
                f"Could not find a title column in merged_main. "
                f"Available columns: {list(matched_df.columns)}"
            )
        articles = matched_df[["film_id", title_col]].rename(columns={title_col: "article_title"})

    articles = articles.copy()
    articles["film_id"] = articles["film_id"].astype(str).str.strip()
    articles["article_title"] = articles["article_title"].astype(str).str.strip()
    articles = articles[
        (articles["film_id"] != "")
        & (articles["article_title"] != "")
        & (articles["article_title"].str.lower() != "nan")
    ].drop_duplicates(subset=["article_title"])

    return articles.reset_index(drop=True)


def run_stage(
    config_path: Path | str = "config.yaml",
    *,
    fetch: bool = False,
    sample_size: int | None = None,
) -> dict[str, Any]:
    """Execute Role 2 API ingestion (optional) and multi-source integration."""
    config = load_config(config_path)
    paths_cfg = config.get("paths", {})
    twist_cfg = config.get("personal_twist", {})

    log_path = Path(paths_cfg.get("log_file", "logs/pipeline.log"))
    setup_logging(log_path)

    raw_folder = Path(paths_cfg.get("raw_folder", "data/raw"))
    interim_folder = Path(paths_cfg.get("interim_folder", "data/interim"))
    final_folder = Path(paths_cfg.get("final_folder", "data/final"))
    figures_folder = Path(paths_cfg.get("figures_folder", "reports/figures"))

    year_start = twist_cfg.get("year_start")
    year_end = twist_cfg.get("year_end")
    twist_label = str(twist_cfg.get("label", "All Years"))

    wikidata_raw = _load_latest_wikidata_csv(raw_folder)
    wikidata_films = aggregate_wikidata_to_film_level(
        wikidata_raw,
        year_start=int(year_start) if year_start is not None else None,
        year_end=int(year_end) if year_end is not None else None,
    )
    wiki_films = _load_wikipedia_films(config)

    review_path = Path(paths_cfg.get("title_match_review_file", interim_folder / "title_match_review.csv"))
    review_df = pd.read_csv(review_path, dtype=str, encoding="utf-8") if review_path.exists() else None

    # 1. Perform main merge FIRST so every matched film carries its real Wikidata film_id
    merged_main, main_audit = merge_wikipedia_and_wikidata(
        wiki_films,
        wikidata_films,
        title_match_review_df=review_df,
    )

    # 2. Optionally fetch Wikimedia Pageviews using real film_id + resolved article_title
    if fetch:
        articles_input = _build_articles_for_fetch(merged_main, wikidata_films)
        if sample_size is not None and sample_size > 0:
            articles_input = articles_input.head(sample_size)
            logger.info("Running API fetch in sample mode: %d articles", len(articles_input))
        logger.info("Fetching pageviews for %d unique articles with real film_id values.", len(articles_input))
        fetch_pageviews_for_articles(articles_input, config)

    # 3. Parse cached pageviews JSON offline and attach to integrated films
    pageviews_csv = Path(paths_cfg.get("pageviews_file", final_folder / "page_views.csv"))
    pageviews_df = parse_pageviews_raw(raw_folder, output_csv=pageviews_csv)

    integrated_df, pv_audit = merge_films_with_pageviews(merged_main, pageviews_df)

    integrated_out = Path(paths_cfg.get("integrated_films_file", interim_folder / "integrated_films.csv"))
    integrated_out.parent.mkdir(parents=True, exist_ok=True)
    integrated_df.to_csv(integrated_out, index=False, encoding="utf-8")

    report_path = Path(paths_cfg.get("integration_report", "reports/integration_report.md"))
    write_integration_report([main_audit, pv_audit], integrated_df, report_path)

    fig_path = figures_folder / "fig_merge_match_counts.png"
    make_merge_match_figure(main_audit, fig_path, title_suffix=twist_label)

    logger.info("Role 2 API & Integration stage completed successfully.")
    return {
        "integrated_rows": len(integrated_df),
        "pageviews_rows": len(pageviews_df),
        "main_audit": main_audit,
        "pv_audit": pv_audit,
        "figure_path": str(fig_path),
        "report_path": str(report_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Role 2: API and Integration stage.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Run strictly from cached raw files (default).")
    mode.add_argument("--fetch", action="store_true", help="Fetch Wikimedia Pageviews API before integrating.")
    parser.add_argument("--sample", type=int, default=None, help="Optional article sample size when --fetch is set.")
    args = parser.parse_args()
    run_stage(config_path=args.config, fetch=args.fetch, sample_size=args.sample)


if __name__ == "__main__":
    main()