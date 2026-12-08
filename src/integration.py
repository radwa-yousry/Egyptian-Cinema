"""Role 2: Multi-source integration, cardinality checks, integration report, and merge figure.

Project 11 — Egyptian Cinema Dataset (1990s personal twist).
Merges:
  1. Cleaned Wikipedia film list <-> Aggregated Wikidata films (main merge)
  2. Integrated films <-> Wikimedia Pageviews summary
Produces:
  - data/interim/integrated_films.csv
  - reports/integration_report.md
  - reports/figures/fig_merge_match_counts.png (Common Figure 3)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


logger = logging.getLogger("egyptian_cinema.integration")


@dataclass
class MergeAudit:
    """Structured record of a single merge step for reports and figures."""

    merge_name: str
    left_name: str
    right_name: str
    keys: list[str]
    expected_cardinality: str
    actual_cardinality: str
    left_rows_before: int
    right_rows_before: int
    matched_both: int
    left_only: int
    right_only: int
    total_after: int
    notes: str = ""

    @property
    def match_rate_left_pct(self) -> float:
        if self.left_rows_before == 0:
            return 0.0
        return round(100.0 * self.matched_both / self.left_rows_before, 2)


def normalize_title_basic(title: Any) -> str:
    """Lightweight title normalizer used as fallback when Role 3/4 columns are absent."""
    if pd.isna(title):
        return ""
    text = str(title).strip().lower()
    text = re.sub(r"[^\w\s\u0600-\u06FF]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_wikidata_qid(uri_or_id: Any) -> str:
    """Extract Q-ID (e.g., Q100260765) from a Wikidata entity URI or pass through."""
    if pd.isna(uri_or_id):
        return ""
    s = str(uri_or_id).strip()
    if "/" in s:
        return s.rsplit("/", 1)[-1]
    return s


def _detect_cardinality(left_df: pd.DataFrame, right_df: pd.DataFrame, keys: list[str]) -> str:
    """Determine actual key cardinality (one-to-one, many-to-one, one-to-many, many-to-many)."""
    left_unique = not left_df.duplicated(subset=keys).any()
    right_unique = not right_df.duplicated(subset=keys).any()
    if left_unique and right_unique:
        return "one-to-one"
    if not left_unique and right_unique:
        return "many-to-one"
    if left_unique and not right_unique:
        return "one-to-many"
    return "many-to-many"


def aggregate_wikidata_to_film_level(
    wikidata_df: pd.DataFrame,
    year_start: int | None = None,
    year_end: int | None = None,
) -> pd.DataFrame:
    """Collapse multi-row Wikidata export (1 row per film-genre-director) to 1 row per film_id.

    Preserves ``genres_list``, ``directors_list``, ``genre_count``, and ``director_count``
    so the main film-level merge has ``one-to-one`` / ``many-to-one`` cardinality.
    """
    if wikidata_df.empty:
        return pd.DataFrame(
            columns=[
                "film_id",
                "wikidata_title",
                "release_year",
                "genres_list",
                "directors_list",
                "genre_count",
                "director_count",
            ]
        )

    df = wikidata_df.copy()
    id_col = "film_id" if "film_id" in df.columns else "film"
    title_col = "wikidata_title" if "wikidata_title" in df.columns else "filmLabel"

    df["film_id"] = df[id_col].apply(extract_wikidata_qid)
    df = df[df["film_id"] != ""].copy()

    if "release_year" in df.columns:
        df["release_year"] = pd.to_numeric(df["release_year"], errors="coerce").astype("Int64")
    elif "releaseDate" in df.columns:
        df["release_year"] = (
            pd.to_numeric(df["releaseDate"].astype(str).str.slice(0, 4), errors="coerce")
            .astype("Int64")
        )
    else:
        df["release_year"] = pd.Series(pd.NA, index=df.index, dtype="Int64")

    if year_start is not None and year_end is not None:
        # Keep rows within the configured personal-twist window (plus missing year if any)
        in_window = df["release_year"].between(year_start, year_end, inclusive="both")
        df = df[in_window.fillna(False)].copy()

    def _join_unique(series: pd.Series) -> str:
        vals = [str(v).strip() for v in series.dropna() if str(v).strip()]
        return " | ".join(dict.fromkeys(vals))

    def _count_unique(series: pd.Series) -> int:
        vals = {str(v).strip() for v in series.dropna() if str(v).strip()}
        return len(vals)

    genre_col = "genreLabel" if "genreLabel" in df.columns else "genre"
    director_col = "directorLabel" if "directorLabel" in df.columns else "director"

    agg_dict: dict[str, Any] = {
        title_col: "first",
        "release_year": "min",
    }
    if genre_col in df.columns:
        agg_dict[genre_col] = [_join_unique, _count_unique]
    if director_col in df.columns:
        agg_dict[director_col] = [_join_unique, _count_unique]

    grouped = df.groupby("film_id", as_index=False).agg(agg_dict)

    # Flatten MultiIndex columns cleanly
    flat_cols: list[str] = []
    for col in grouped.columns:
        if isinstance(col, tuple):
            base, func = col
            if func in ("", "first", "min"):
                flat_cols.append(base)
            elif base == genre_col and func == "_join_unique":
                flat_cols.append("genres_list")
            elif base == genre_col and func == "_count_unique":
                flat_cols.append("genre_count")
            elif base == director_col and func == "_join_unique":
                flat_cols.append("directors_list")
            elif base == director_col and func == "_count_unique":
                flat_cols.append("director_count")
            else:
                flat_cols.append(f"{base}_{func}")
        else:
            flat_cols.append(col)
    grouped.columns = flat_cols
    grouped = grouped.rename(columns={title_col: "wikidata_title"})
    grouped["title_norm"] = grouped["wikidata_title"].apply(normalize_title_basic)
    return grouped


def merge_wikipedia_and_wikidata(
    wiki_df: pd.DataFrame,
    wikidata_films_df: pd.DataFrame,
    title_match_review_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, MergeAudit]:
    """Main merge: link scraped Wikipedia films to Wikidata films.

    Uses Role 4's ``title_match_review_df`` (accepted matches) if provided;
    otherwise falls back to exact normalized ``(title_norm, release_year)``.
    Checks key cardinality and counts ``both``, ``left_only``, and ``right_only``.
    """
    left = wiki_df.copy()
    right = wikidata_films_df.copy()

    if "title_norm" not in left.columns:
        src_title_col = "title_en" if "title_en" in left.columns else "title"
        left["title_norm"] = left[src_title_col].apply(normalize_title_basic)
    if "release_year" not in left.columns and "year" in left.columns:
        left["release_year"] = pd.to_numeric(left["year"], errors="coerce").astype("Int64")
    else:
        left["release_year"] = pd.to_numeric(left.get("release_year"), errors="coerce").astype("Int64")

    if "title_norm" not in right.columns:
        right["title_norm"] = right["wikidata_title"].apply(normalize_title_basic)

    # Path A: Use reviewed fuzzy matches from Role 4 if available
    if title_match_review_df is not None and not title_match_review_df.empty:
        review = title_match_review_df.copy()
        if "match_status" in review.columns:
            accepted = review[review["match_status"].str.lower().isin(["accepted", "approved", "exact"])].copy()
        elif "approved" in review.columns:
            accepted = review[review["approved"].astype(bool)].copy()
        else:
            accepted = review.copy()

        # Attach film_id from reviewed matches onto Wikipedia rows
        join_key = "wiki_row_id" if "wiki_row_id" in left.columns and "wiki_row_id" in accepted.columns else "title_norm"
        accepted = accepted.drop_duplicates(subset=[join_key])
        left = left.merge(
            accepted[[join_key, "film_id"]].dropna(subset=["film_id"]),
            on=join_key,
            how="left",
        )
        merge_keys = ["film_id"]
        # Ensure rows without a matched film_id get distinct keys for outer accounting
        left_for_merge = left.copy()
        missing_mask = left_for_merge["film_id"].isna() | (left_for_merge["film_id"] == "")
        left_for_merge.loc[missing_mask, "film_id"] = [
            f"UNMATCHED_WIKI_{i}" for i in range(int(missing_mask.sum()))
        ]
        expected_card = "many-to-one"
        actual_card = _detect_cardinality(left_for_merge, right, merge_keys)
        merged = pd.merge(
            left_for_merge,
            right,
            on=merge_keys,
            how="outer",
            indicator="_merge_source",
            suffixes=("_wiki", "_wikidata"),
        )
        notes = "Merged via Role 4 accepted title_match_review links on film_id."
    else:
        # Path B: Deterministic composite key (title_norm, release_year)
        merge_keys = ["title_norm", "release_year"]
        left_dedup = left.drop_duplicates(subset=merge_keys).copy()
        right_dedup = right.drop_duplicates(subset=merge_keys).copy()
        expected_card = "one-to-one"
        actual_card = _detect_cardinality(left_dedup, right_dedup, merge_keys)
        merged = pd.merge(
            left_dedup,
            right_dedup,
            on=merge_keys,
            how="outer",
            indicator="_merge_source",
            suffixes=("_wiki", "_wikidata"),
        )
        left = left_dedup
        right = right_dedup
        notes = "Merged on composite key (title_norm, release_year) after per-source deduplication."

    counts = merged["_merge_source"].value_counts().to_dict()
    audit = MergeAudit(
        merge_name="Main Merge: Wikipedia Films <-> Wikidata Films",
        left_name="Wikipedia Cleaned Films",
        right_name="Wikidata Unique Films",
        keys=merge_keys,
        expected_cardinality=expected_card,
        actual_cardinality=actual_card,
        left_rows_before=len(left),
        right_rows_before=len(right),
        matched_both=int(counts.get("both", 0)),
        left_only=int(counts.get("left_only", 0)),
        right_only=int(counts.get("right_only", 0)),
        total_after=len(merged),
        notes=notes,
    )
    logger.info(
        "%s | keys=%s | cardinality=%s | both=%d, left_only=%d, right_only=%d",
        audit.merge_name,
        merge_keys,
        actual_card,
        audit.matched_both,
        audit.left_only,
        audit.right_only,
    )
    return merged, audit


def merge_films_with_pageviews(
    films_df: pd.DataFrame,
    pageviews_df: pd.DataFrame,
) -> tuple[pd.DataFrame, MergeAudit]:
    """Attach film-level Wikimedia pageview summaries to the integrated films table.

    Validates that every matched film has either a page-view summary or an
    explicit ``pageview_status`` reason (e.g. ``missing_article``, ``no_wikipedia_article``).
    """
    left = films_df.copy()
    if "article_title" not in left.columns:
        left["article_title"] = pd.NA

    if pageviews_df.empty:
        pv_summary = pd.DataFrame(
            columns=[
                "article_title",
                "resolved_title",
                "was_redirected",
                "total_views",
                "mean_monthly_views",
                "max_monthly_views",
                "months_with_data",
                "pageview_status",
            ]
        )
    else:
        pv = pageviews_df.copy()
        pv["views_num"] = pd.to_numeric(pv["views"], errors="coerce")
        pv_summary = (
            pv.groupby("article_title", as_index=False)
            .agg(
                resolved_title=("resolved_title", "first"),
                was_redirected=("was_redirected", "any"),
                total_views=("views_num", "sum"),
                mean_monthly_views=("views_num", "mean"),
                max_monthly_views=("views_num", "max"),
                months_with_data=("views_num", "count"),
                pageview_status=("status", "first"),
            )
        )
        # If no valid months exist, sum() returns 0 in pandas; set to NA for missing_article
        no_data = pv_summary["months_with_data"] == 0
        pv_summary.loc[no_data, ["total_views", "mean_monthly_views", "max_monthly_views"]] = pd.NA

    merge_keys = ["article_title"]
    actual_card = (
        _detect_cardinality(left.dropna(subset=merge_keys), pv_summary, merge_keys)
        if not pv_summary.empty and not left.dropna(subset=merge_keys).empty
        else "many-to-one"
    )

    merged = pd.merge(
        left,
        pv_summary,
        on=merge_keys,
        how="left",
        indicator="_pv_merge",
    )

    # Guarantee every row has an explicit pageview_status reason
    merged.loc[merged["article_title"].isna(), "pageview_status"] = "no_wikipedia_article"
    merged["pageview_status"] = merged["pageview_status"].fillna("not_fetched")

    counts = merged["_pv_merge"].value_counts().to_dict()
    matched_both = int(counts.get("both", 0))
    left_only = int(counts.get("left_only", 0))
    right_only = int(len(pv_summary) - pv_summary["article_title"].isin(left["article_title"]).sum())

    audit = MergeAudit(
        merge_name="Secondary Merge: Integrated Films <-> Wikimedia Pageviews",
        left_name="Integrated Films (Wiki + Wikidata)",
        right_name="Pageviews Film Summary",
        keys=merge_keys,
        expected_cardinality="one-to-one / many-to-one",
        actual_cardinality=actual_card,
        left_rows_before=len(left),
        right_rows_before=len(pv_summary),
        matched_both=matched_both,
        left_only=left_only,
        right_only=max(0, right_only),
        total_after=len(merged),
        notes="Left join preserving all films; unmatched films carry explicit pageview_status reasons.",
    )
    logger.info(
        "%s | keys=%s | cardinality=%s | both=%d, left_only=%d, right_only=%d",
        audit.merge_name,
        merge_keys,
        actual_card,
        audit.matched_both,
        audit.left_only,
        audit.right_only,
    )
    return merged, audit


def make_merge_match_figure(
    main_audit: MergeAudit,
    output_path: Path | str,
    title_suffix: str = "1990s",
) -> Path:
    """Create Common Figure 3 using pandas plotting tools.

    Shows how many rows matched vs. came from only one side in the main merge.
    """
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    counts_series = pd.Series(
        {
            "Matched (Both Sources)": main_audit.matched_both,
            f"{main_audit.left_name} Only": main_audit.left_only,
            f"{main_audit.right_name} Only": main_audit.right_only,
        },
        name="row_count",
    ).sort_values(ascending=False)

    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    colors = ["#2A7B88", "#D97706", "#64748B"][: len(counts_series)]
    counts_series.plot(kind="bar", ax=ax, color=colors, edgecolor="#1E293B", linewidth=0.8)

    ax.set_title(
        f"Main Merge Row Match Counts: Wikipedia vs. Wikidata ({title_suffix})",
        fontsize=12,
        fontweight="bold",
        pad=12,
    )
    ax.set_xlabel("Merge Outcome Category", fontsize=10)
    ax.set_ylabel("Number of Film Records (count)", fontsize=10)
    ax.tick_params(axis="x", rotation=15)
    ax.grid(axis="y", linestyle="--", alpha=0.4)

    for patch in ax.patches:
        height = patch.get_height()
        ax.annotate(
            f"{int(height):,}",
            (patch.get_x() + patch.get_width() / 2.0, height),
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
            xytext=(0, 3),
            textcoords="offset points",
        )

    plt.tight_layout()
    fig.savefig(out_p, dpi=150, bbox_inches="tight")
    plt.close(fig)
    logger.info("Saved Common Figure 3 to %s", out_p)
    return out_p


def write_integration_report(
    audits: list[MergeAudit],
    integrated_df: pd.DataFrame,
    report_path: Path | str,
) -> Path:
    """Write ``reports/integration_report.md`` with keys, cardinality, and row counts."""
    out_p = Path(report_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        "# Integration Report — Egyptian Cinema Dataset (Project 11)",
        "",
        f"Generated at (UTC): `{now_utc}`",
        "",
        "## Summary of Merges",
        "",
        "| Merge | Keys | Expected Cardinality | Actual Cardinality | Left Before | Right Before | Matched (Both) | Left Only | Right Only | Total After | Left Match % |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for a in audits:
        lines.append(
            f"| {a.merge_name} | `{', '.join(a.keys)}` | {a.expected_cardinality} | "
            f"{a.actual_cardinality} | {a.left_rows_before:,} | {a.right_rows_before:,} | "
            f"{a.matched_both:,} | {a.left_only:,} | {a.right_only:,} | "
            f"{a.total_after:,} | {a.match_rate_left_pct:.2f}% |"
        )

    lines.extend(["", "## Merge Details & Cardinality Notes", ""])
    for a in audits:
        lines.append(f"### {a.merge_name}")
        lines.append(f"- **Keys:** `{', '.join(a.keys)}`")
        lines.append(f"- **Cardinality:** expected `{a.expected_cardinality}`, observed `{a.actual_cardinality}`")
        lines.append(
            f"- **Row counts:** left={a.left_rows_before:,}, right={a.right_rows_before:,} "
            f"-> both={a.matched_both:,}, left_only={a.left_only:,}, right_only={a.right_only:,}, "
            f"total_after={a.total_after:,}"
        )
        if a.notes:
            lines.append(f"- **Notes:** {a.notes}")
        lines.append("")

    if "pageview_status" in integrated_df.columns:
        status_counts = integrated_df["pageview_status"].value_counts(dropna=False)
        lines.extend(
            [
                "## Pageviews Coverage Breakdown",
                "",
                "| Pageview Status | Film Count |",
                "| :--- | ---: |",
            ]
        )
        for status_val, cnt in status_counts.items():
            lines.append(f"| `{status_val}` | {int(cnt):,} |")
        lines.append("")

    out_p.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Wrote integration report to %s", out_p)
    return out_p
