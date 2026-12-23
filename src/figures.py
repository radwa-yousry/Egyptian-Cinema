"""Role 5 - The six project figures and their notes, all drawn with pandas."""
from __future__ import annotations

import logging
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.dates import parse_pageview_months
from src.integration import (
    aggregate_wikidata_to_film_level,
    make_merge_match_figure,
    merge_wikipedia_and_wikidata,
)

logger = logging.getLogger(__name__)


def _save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info("Saved figure %s", path.name)


def _latin(text: str) -> str:
    """matplotlib cannot join Arabic letters, so Arabic-only names show as their ID."""
    return "" if re.search(r"[\u0600-\u06FF]", str(text)) else str(text)


def decade_figure(table: pd.DataFrame, path: Path) -> str:
    fig, ax = plt.subplots(figsize=(9, 5))
    if table.empty:
        ax.set(title="Egyptian films per release decade (Wikidata)", xlabel="Decade", ylabel="Films")
        _save(fig, path)
        return "No films with a known release year in Wikidata."
    table.plot(kind="bar", x="decade", y="films", ax=ax, legend=False, color="#2A7B88")
    ax.set(title="Egyptian films per release decade (Wikidata)", xlabel="Decade", ylabel="Films")
    ax.bar_label(ax.containers[0])
    _save(fig, path)
    peak = table.loc[table["films"].idxmax()]
    return (f"The {int(peak['decade'])}s have the most films ({int(peak['films'])}) among "
            f"{int(table['films'].sum())} films with a known year. The counts show Wikidata "
            "coverage, not total production, and the current decade is not finished.")


def director_figure(table: pd.DataFrame, path: Path) -> str:
    fig, ax = plt.subplots(figsize=(9, 6))
    if table.empty:
        ax.set(title="Top directors by number of films (Wikidata)", xlabel="Films", ylabel="Director")
        _save(fig, path)
        return "No directors found in Wikidata."
    base_labels = [_latin(n) or i for n, i in zip(table["director_name"], table["director_id"])]
    data = table.assign(label=base_labels).iloc[::-1]
    data.plot(kind="barh", x="label", y="films", ax=ax, legend=False, color="#2A7B88")
    ax.set(title=f"Top {len(data)} directors by number of films (Wikidata)",
           xlabel="Films", ylabel="Director")
    ax.bar_label(ax.containers[0])
    _save(fig, path)
    leader = base_labels[0]
    return (f"{leader} leads with {int(table['films'].iloc[0])} films. "
            "Films with no director in Wikidata are not counted.")


def pageviews_figure(views: pd.DataFrame, path: Path, top_n: int) -> str:
    """Monthly views of the most viewed articles (one line per article)."""
    data = parse_pageview_months(views)
    data["views"] = pd.to_numeric(data["views"], errors="coerce")
    data = data.dropna(subset=["views", "month_utc"])
    data = data.drop_duplicates(["article_title", "month_utc"])
    totals = data.groupby("article_title")["views"].sum().nlargest(top_n)
    monthly = data[data["article_title"].isin(totals.index)].pivot_table(
        index="month_utc", columns="article_title", values="views", aggfunc="sum"
    )[list(totals.index)]
    fig, ax = plt.subplots(figsize=(11, 5.5))
    monthly.plot(ax=ax)
    ax.set(title=f"Monthly page views of the {len(totals)} most viewed films",
           xlabel="Month (UTC)", ylabel="Views")
    ax.legend(title="Article", fontsize=8)
    _save(fig, path)
    return (f"'{totals.index[0]}' has the most views ({int(totals.iloc[0]):,} in total). "
            "Page views measure present-day interest, which release counts cannot show.")


def missing_figure(raw_rows: pd.DataFrame, films: pd.DataFrame, genres: pd.DataFrame,
                   directors: pd.DataFrame, path: Path) -> str:
    """Before = raw export rows. After = one row per film."""
    before = raw_rows[["filmLabel", "releaseDate", "genre", "director"]].isna().mean() * 100
    before.index = ["title", "release date", "genre", "director"]
    after = pd.Series({
        "title": films["title"].isna().mean() * 100,
        "release date": films["release_date_utc"].isna().mean() * 100,
        "genre": (~films["film_id"].isin(genres["film_id"])).mean() * 100,
        "director": (~films["film_id"].isin(directors["film_id"])).mean() * 100,
    })
    data = pd.DataFrame({"Before (raw rows)": before, "After (one row per film)": after})
    fig, ax = plt.subplots(figsize=(9, 5))
    data.plot(kind="barh", ax=ax, color=["#D97706", "#2A7B88"])
    ax.set(title="Share of missing values before and after cleaning (Wikidata)",
           xlabel="Missing (%)", ylabel="Column")
    for container in ax.containers:
        ax.bar_label(container, fmt="%.1f", fontsize=8)
    _save(fig, path)
    worst = after.idxmax()
    return (f"'{worst}' is the most incomplete column ({after[worst]:.1f}% of films). "
            "Shares move because duplicate rows are collapsed; no value is filled in.")


def year_figure(raw_rows: pd.DataFrame, films: pd.DataFrame, path: Path) -> str:
    """Main numeric column (release year) before and after one-row-per-film."""
    before = raw_rows["release_year"].dropna().astype(int)
    after = films["release_year"].dropna().astype(int)
    fig, ax = plt.subplots(figsize=(9, 5))
    if before.empty and after.empty:
        ax.set(title="Release year before and after cleaning (Wikidata)",
               xlabel="Release year", ylabel="Count")
        _save(fig, path)
        return "No valid release years available before or after cleaning."
    ref = before if not before.empty else after
    bins = range(ref.min() // 5 * 5, ref.max() + 6, 5)
    if not before.empty:
        before.plot(kind="hist", bins=bins, ax=ax, alpha=0.5, color="#D97706", label="Before (raw rows)")
    if not after.empty:
        after.plot(kind="hist", bins=bins, ax=ax, alpha=0.7, color="#2A7B88", label="After (one per film)")
    ax.set(title="Release year before and after cleaning (Wikidata)",
           xlabel="Release year", ylabel="Count")
    ax.legend()
    _save(fig, path)
    return (f"The dated values drop from {len(before):,} rows to {len(after):,} films, so raw rows "
            "over-count films that have several genres, directors or dates.")


def match_figure(cfg: dict, path: Path) -> str:
    """Re-use Role 2's merge and plot so the numbers agree with the integration report."""
    paths = cfg["paths"]
    wiki = pd.read_csv(paths["cleaned_data_file"], dtype=str)
    review = pd.read_csv(paths["title_match_review_file"], dtype=str)
    raw = pd.read_csv(sorted(Path(paths["raw_folder"]).glob("wikidata_films_*.csv"))[-1], dtype=str)
    _, audit = merge_wikipedia_and_wikidata(wiki, aggregate_wikidata_to_film_level(raw), review)
    make_merge_match_figure(audit, path, title_suffix="1990-1999 list vs all years")
    return (f"{audit.matched_both} of {audit.left_rows_before} scraped films matched Wikidata. "
            f"The large Wikidata-only count ({audit.right_only:,}) is expected: the scraped "
            "lists cover 1990-1999 only.")


def build_figures(cfg: dict, tables: dict[str, pd.DataFrame]) -> list[str]:
    """Draw every figure and write visualization_notes.md. Returns pending figures."""
    folder = Path(cfg["paths"]["figures_folder"])
    transform_cfg = cfg.get("transform", {})
    top_n_viewed = int(transform_cfg.get("top_n_viewed", 10))
    notes, pending = {}, []

    notes["fig1_films_per_decade.png"] = decade_figure(
        tables["films_per_decade"], folder / "fig1_films_per_decade.png")
    notes["fig2_top_directors.png"] = director_figure(
        tables["top_directors"], folder / "fig2_top_directors.png")

    name = "fig3_monthly_pageviews.png"
    views_file = Path(cfg["paths"]["pageviews_file"])
    views = pd.read_csv(views_file, dtype={"timestamp_utc": str}) if views_file.exists() else pd.DataFrame()
    if not views.empty and "views" in views.columns and pd.to_numeric(views["views"], errors="coerce").notna().any():
        notes[name] = pageviews_figure(views, folder / name, top_n_viewed)
    else:
        pending.append(name)
        notes[name] = ("PENDING: no page-view data yet. Run "
                       "`python run_api_integration_stage.py --fetch`, then this stage again.")
        logger.warning("Figure 3 skipped: no page-view data in %s", views_file)

    notes["fig4_missing_before_after.png"] = missing_figure(
        tables["wikidata_rows"], tables["films_dated"], tables["film_genre"],
        tables["film_director"], folder / "fig4_missing_before_after.png")
    notes["fig5_release_year_before_after.png"] = year_figure(
        tables["wikidata_rows"], tables["films_dated"],
        folder / "fig5_release_year_before_after.png")
    notes["fig6_matched_vs_one_source.png"] = match_figure(
        cfg, folder / "fig6_matched_vs_one_source.png")

    text = "# Visualization notes\n\n" + "\n".join(f"## {k}\n{v}\n" for k, v in notes.items())
    (folder.parent / "visualization_notes.md").write_text(text, encoding="utf-8")
    return pending
