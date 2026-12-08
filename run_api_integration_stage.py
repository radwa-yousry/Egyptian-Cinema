"""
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
    """Load cleaned Wikipedia films if produced by Role 3/4, or return empty typed frame."""
    paths_cfg = config.get("paths", {})
    candidates = [
        Path(paths_cfg.get("wikipedia_cleaned_file", "data/interim/wikipedia_films_cleaned.csv")),
        Path(paths_cfg.get("cleaned_data_file", "data/interim/films_cleaned.csv")),
    ]
    for cand in candidates:
        if cand.exists():
            logger.info("Loading Wikipedia films table: %s", cand)
            return pd.read_csv(cand, dtype=str, encoding="utf-8")
    logger.warning(
        "No cleaned Wikipedia film file found (%s); proceeding with empty left table for schema-safe integration.",
        [str(c) for c in candidates],
    )
    return pd.DataFrame(columns=["film_id", "title_en", "release_year", "article_title"])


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

    if fetch:
        # Build article list from Wikipedia films (or Wikidata titles if Wiki not yet scraped)
        if not wiki_films.empty and "article_title" in wiki_films.columns:
            articles_input = wiki_films[["article_title"]].copy()
            articles_input["film_id"] = wiki_films.get("film_id", pd.Series(range(len(wiki_films))))
        else:
            articles_input = wikidata_films[["film_id", "wikidata_title"]].rename(
                columns={"wikidata_title": "article_title"}
            )
        if sample_size is not None and sample_size > 0:
            articles_input = articles_input.head(sample_size)
            logger.info("Running API fetch in sample mode: %d articles", len(articles_input))
        fetch_pageviews_for_articles(articles_input, config)

    pageviews_csv = Path(paths_cfg.get("pageviews_file", final_folder / "page_views.csv"))
    pageviews_df = parse_pageviews_raw(raw_folder, output_csv=pageviews_csv)

    merged_main, main_audit = merge_wikipedia_and_wikidata(
        wiki_films,
        wikidata_films,
        title_match_review_df=review_df,
    )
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
