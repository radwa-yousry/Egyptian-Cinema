"""Role 4 - Cleaning lead.

Keeps Wikipedia film records, applies safe deduplication,
documents missing values, and creates reviewed Wikidata title matches.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
import yaml

from src.integration import aggregate_wikidata_to_film_level


ROOT = Path(__file__).resolve().parents[1]

with (ROOT / "config.yaml").open(encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)

PATHS = CONFIG["paths"]
CLEANING = CONFIG.get("cleaning", {})

WIKI_FILE = ROOT / PATHS["wikipedia_cleaned_file"]
CLEANED_FILE = ROOT / PATHS["cleaned_data_file"]
REVIEW_FILE = ROOT / PATHS["title_match_review_file"]

RAW_DIR = ROOT / PATHS["raw_folder"]
REJECTED_DIR = ROOT / PATHS["rejected_folder"]
REPORTS_DIR = ROOT / "reports"

CHANGELOG_FILE = REPORTS_DIR / "cleaning_changelog.csv"
MISSING_FILE = REPORTS_DIR / "missing_value_report.csv"
REJECTED_FILE = REJECTED_DIR / "rejected_rows.csv"
REVIEW_REPORT_FILE = REPORTS_DIR / "title_match_review.csv"
SUMMARY_FILE = REPORTS_DIR / "cleaning_report.md"


def normalize_title(value: object) -> str:
    """Normalize a title without deleting useful parenthetical translations."""
    if pd.isna(value):
        return ""

    value = str(value).lower()
    value = value.replace("’", "'").replace("‘", "'")
    value = value.replace("–", "-").replace("—", "-")
    value = re.sub(r"\[[^\]]*\]", " ", value)
    value = re.sub(r"[^\w\s'-]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def title_variants(title: object, article: object = "") -> list[str]:
    """Return full title, parenthetical parts, outside part, and article title."""
    title = "" if pd.isna(title) else str(title).strip()
    article = "" if pd.isna(article) else str(article).strip()

    values = [title]
    values.extend(re.findall(r"\(([^()]*)\)", title))
    values.append(re.sub(r"\([^()]*\)", " ", title))

    if article:
        values.append(article)
        values.extend(re.findall(r"\(([^()]*)\)", article))
        values.append(re.sub(r"\([^()]*\)", " ", article))

    result = []
    seen = set()

    for value in values:
        normalized = normalize_title(value)
        if normalized and normalized not in seen:
            result.append(normalized)
            seen.add(normalized)

    return result


def log_change(
    rows: list[dict],
    step: str,
    column: str,
    rule: str,
    affected: int,
    example: str = "",
) -> None:
    rows.append({
        "step": step,
        "column": column,
        "rule": rule,
        "rows_affected": int(affected),
        "before_after_example": example,
    })


def build_missing_report(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    for column in df.columns:
        missing = int(df[column].isna().sum())
        rows.append({
            "column": column,
            "total_rows": len(df),
            "missing_rows": missing,
            "missing_percentage": round(
                missing / len(df) * 100, 2
            ) if len(df) else 0,
            "policy": (
                "Keep missing; exclude only from analyses requiring this field"
                if missing else "No missing values"
            ),
        })

    return pd.DataFrame(rows)


def prepare_wikipedia(df: pd.DataFrame, changes: list[dict]):
    df = df.copy()
    original_count = len(df)

    required = ["row_uid", "source_year", "title_ar_raw"]
    missing_columns = [c for c in required if c not in df.columns]

    if missing_columns:
        raise ValueError(
            f"Wikipedia input is missing required columns: {missing_columns}"
        )

    df["source_year"] = pd.to_numeric(
        df["source_year"], errors="coerce"
    ).astype("Int64")

    df["wiki_row_id"] = df["row_uid"].astype("string")

    df["title"] = df["title_ar_raw"]
    df["year"] = df["source_year"]
    df["director"] = df.get(
        "director_raw",
        pd.Series(index=df.index, dtype="object")
    )
    df["genres"] = df.get(
        "genre_raw",
        pd.Series(index=df.index, dtype="object")
    )

    df["title_norm"] = df.apply(
        lambda r: (
            normalize_title(r.get("article_title"))
            or normalize_title(r.get("title_ar_raw"))
        ),
        axis=1,
    )
    df["release_year"] = df["source_year"]

    invalid_id = (
        df["row_uid"].isna()
        | df["row_uid"].astype(str).str.strip().eq("")
    )
    invalid_title = (
        df["title_ar_raw"].isna()
        | df["title_ar_raw"].astype(str).str.strip().eq("")
    )

    rejected_parts = []

    if invalid_id.any():
        rejected_parts.append(
            df.loc[invalid_id].assign(reject_reason="missing_row_uid")
        )

    if invalid_title.any():
        rejected_parts.append(
            df.loc[invalid_title & ~invalid_id].assign(
                reject_reason="missing_title"
            )
        )

    invalid = invalid_id | invalid_title
    df = df.loc[~invalid].copy()

    duplicate_id = df["row_uid"].duplicated(keep="first")

    if duplicate_id.any():
        rejected_parts.append(
            df.loc[duplicate_id].assign(
                reject_reason="duplicate_source_row_uid"
            )
        )

    df = df.loc[~duplicate_id].copy()

    log_change(
        changes,
        "deduplication",
        "row_uid",
        "Remove repeated source row IDs only; retain similar titles in the same year",
        int(duplicate_id.sum()),
    )

    missing_year = int(df["source_year"].isna().sum())
    log_change(
        changes,
        "missing_values",
        "source_year",
        "Keep record; exclude from decade/year analyses until year is available",
        missing_year,
    )

    for column in ["director_raw", "genre_raw", "cast_raw", "article_title"]:
        if column in df.columns:
            count = int(df[column].isna().sum())
            log_change(
                changes,
                "missing_values",
                column,
                "Keep missing value; do not invent information",
                count,
            )

    rejected = (
        pd.concat(rejected_parts, ignore_index=True)
        if rejected_parts else pd.DataFrame()
    )

    if len(df) + len(rejected) != original_count:
        raise AssertionError(
            "Row reconciliation failed: input rows != cleaned + rejected"
        )

    return df, rejected


def create_title_matches(
    wiki: pd.DataFrame,
    wikidata: pd.DataFrame,
) -> pd.DataFrame:
    accept_threshold = float(CLEANING.get("match_accept", 90))
    review_threshold = float(CLEANING.get("match_review", 75))

    results = []

    wikidata = wikidata.copy()
    wikidata["release_year"] = pd.to_numeric(
        wikidata["release_year"], errors="coerce"
    )

    for _, film in wiki.iterrows():
        year = film["source_year"]

        if pd.isna(year):
            candidates = wikidata.iloc[0:0]
        else:
            candidates = wikidata[
                wikidata["release_year"].eq(int(year))
            ]

        variants = title_variants(
            film.get("title_ar_raw"),
            film.get("article_title"),
        )

        scored = []

        for _, candidate in candidates.iterrows():
            candidate_title = normalize_title(
                candidate.get("wikidata_title")
            )

            if not candidate_title or not variants:
                continue

            score = max(
                SequenceMatcher(
                    None, variant, candidate_title
                ).ratio() * 100
                for variant in variants
            )

            scored.append({
                "candidate_film_id": candidate["film_id"],
                "best_wikidata_title": candidate["wikidata_title"],
                "best_score": round(score, 1),
                "candidate_directors": candidate.get("directors_list", ""),
                "candidate_genres": candidate.get("genres_list", ""),
            })

        scored.sort(
            key=lambda x: x["best_score"],
            reverse=True
        )

        best = scored[0] if scored else {}
        second = scored[1] if len(scored) > 1 else {}

        best_score = best.get("best_score", 0.0)
        runner_score = second.get("best_score", 0.0)
        margin = round(best_score - runner_score, 1)

        if not scored:
            status = "unmatched"
        elif best_score >= accept_threshold and margin >= 15:
            status = "accepted"
        elif best_score >= review_threshold:
            status = "review"
        else:
            status = "unmatched"

        results.append({
            "wiki_row_id": film["row_uid"],
            "wiki_title": film.get("title_ar_raw", ""),
            "article_title": film.get("article_title", ""),
            "release_year": year,
            "candidate_film_id": best.get("candidate_film_id", ""),
            "film_id": (
                best.get("candidate_film_id", "")
                if status == "accepted" else ""
            ),
            "best_wikidata_title": best.get("best_wikidata_title", ""),
            "best_score": best_score,
            "runner_up_title": second.get("best_wikidata_title", ""),
            "runner_up_score": runner_score,
            "score_margin": margin,
            "candidate_directors": best.get("candidate_directors", ""),
            "candidate_genres": best.get("candidate_genres", ""),
            "candidate_count": len(scored),
            "match_status": status,
            "decision_reason": (
                "High title similarity and sufficient margin"
                if status == "accepted"
                else "Potential match requires manual review"
                if status == "review"
                else "No sufficiently reliable candidate"
            ),
        })

    review = pd.DataFrame(results)

    accepted = review[review["match_status"].eq("accepted")]
    duplicated_ids = accepted[
        accepted["film_id"].duplicated(keep=False)
    ]["film_id"].dropna().unique()

    if len(duplicated_ids):
        collision = review["film_id"].isin(duplicated_ids)
        review.loc[collision, "match_status"] = "review"
        review.loc[collision, "decision_reason"] = (
            "Same Wikidata ID proposed for multiple Wikipedia records; manual review"
        )
        review.loc[collision, "film_id"] = ""

    return review


def write_cleaning_report(
    raw_count: int,
    cleaned: pd.DataFrame,
    rejected: pd.DataFrame,
    review: pd.DataFrame,
) -> None:
    counts = review["match_status"].value_counts().to_dict()

    report_text = f"""# Role 4 - Cleaning Report

## Input and output
- Wikipedia input rows: {raw_count}
- Retained cleaned film rows: {len(cleaned)}
- Rejected malformed/duplicate source rows: {len(rejected)}

## Missing-value policy
- Missing director: retained; no value is invented.
- Missing genre: retained; excluded only from genre-specific analysis.
- Missing cast: retained; no value is invented.
- Missing article title: retained; title matching uses available title variants.
- Missing year: retained, but excluded from year/decade-specific analysis until resolved.

## Deduplication
Only repeated source row IDs are automatically removed.
Similar titles in the same year are retained because they may represent different films.

## Wikidata title matching
- Accepted: {counts.get("accepted", 0)}
- Review: {counts.get("review", 0)}
- Unmatched: {counts.get("unmatched", 0)}

Automatic acceptance requires:
- Best title score >= {CLEANING.get("match_accept", 90)}
- Score margin over the runner-up >= 15 points
- No duplicate accepted Wikidata ID across Wikipedia records

Review and unmatched records are retained. An unmatched title does not mean the film itself is invalid.

## Output files
- Cleaned data: `{CLEANED_FILE.relative_to(ROOT)}`
- Match review: `{REVIEW_FILE.relative_to(ROOT)}`
- Missing-value report: `{MISSING_FILE.relative_to(ROOT)}`
- Change log: `{CHANGELOG_FILE.relative_to(ROOT)}`
- Rejected rows: `{REJECTED_FILE.relative_to(ROOT)}`
- Match review copy: `{REVIEW_REPORT_FILE.relative_to(ROOT)}`
"""

    SUMMARY_FILE.write_text(report_text, encoding="utf-8")


def main() -> None:
    for folder in [
        CLEANED_FILE.parent,
        REJECTED_DIR,
        REPORTS_DIR,
        REVIEW_FILE.parent,
    ]:
        folder.mkdir(parents=True, exist_ok=True)

    if not WIKI_FILE.exists():
        raise FileNotFoundError(
            f"Wikipedia cleaned file not found: {WIKI_FILE}"
        )

    raw_files = sorted(RAW_DIR.glob("wikidata_films_*.csv"))
    if not raw_files:
        raise FileNotFoundError(
            f"No Wikidata snapshot found in {RAW_DIR}"
        )

    wiki_raw = pd.read_csv(WIKI_FILE)
    changes = []

    cleaned, rejected = prepare_wikipedia(wiki_raw, changes)

    raw_wikidata = pd.read_csv(raw_files[-1], dtype=str)
    wikidata_films = aggregate_wikidata_to_film_level(raw_wikidata)

    review = create_title_matches(cleaned, wikidata_films)

    missing_report = build_missing_report(cleaned)

    log_change(
        changes,
        "title_matching",
        "title",
        "Compare title variants against Wikidata candidates from the same release year",
        len(review),
        "Preserve best score, runner-up score, and score margin",
    )

    log_change(
        changes,
        "title_matching",
        "film_id",
        "Automatically accept only high-score matches with sufficient margin and unique Wikidata ID",
        int(review["match_status"].eq("accepted").sum()),
    )

    cleaned.to_csv(CLEANED_FILE, index=False)
    rejected.to_csv(REJECTED_FILE, index=False)
    review.to_csv(REVIEW_FILE, index=False)
    review.to_csv(REVIEW_REPORT_FILE, index=False)
    missing_report.to_csv(MISSING_FILE, index=False)
    changelog_columns = [
        "step", "column", "rule", "rows_affected", "before_after_example"
    ]
    new_changes = pd.DataFrame(changes, columns=changelog_columns)

    if CHANGELOG_FILE.exists():
        old_changes = pd.read_csv(CHANGELOG_FILE)
        old_changes = old_changes[
            ~old_changes["step"].astype(str).isin(["4", "title_matching",
                                                   "deduplication", "missing_values"])
        ]
        combined_changes = pd.concat(
            [old_changes, new_changes], ignore_index=True
        )
    else:
        combined_changes = new_changes

    combined_changes.to_csv(CHANGELOG_FILE, index=False, encoding="utf-8-sig")

    write_cleaning_report(
        raw_count=len(wiki_raw),
        cleaned=cleaned,
        rejected=rejected,
        review=review,
    )

    print("\n===== ROLE 4 CLEANING COMPLETE =====")
    print(f"Input Wikipedia rows : {len(wiki_raw)}")
    print(f"Cleaned film rows    : {len(cleaned)}")
    print(f"Rejected rows        : {len(rejected)}")

    print("\n===== MATCH STATUS =====")
    print(review["match_status"].value_counts().to_string())

    print("\n===== OUTPUT FILES =====")

    for path in [
        CLEANED_FILE,
        REVIEW_FILE,
        MISSING_FILE,
        CHANGELOG_FILE,
        REJECTED_FILE,
        REVIEW_REPORT_FILE,
        SUMMARY_FILE,
    ]:
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
