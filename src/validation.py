"""Role 6 — Automated validation suite and validation report writer.

Runs at least 10 explicit validation checks against the raw manifest,
interim outputs, and published final dataset, then writes
``reports/validation_report.md`` with each check's name, pass/fail status,
and failing row count.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.integration import extract_wikidata_qid
from src.raw_snapshot import verify_manifest

logger = logging.getLogger("egyptian_cinema.validation")


def check_manifest_integrity(manifest_path: Path) -> tuple[bool, int, str]:
    """Verify raw manifest SHA-256 hashes, noting CRLF/LF ZIP conversion if present."""
    if not manifest_path.exists():
        return False, 1, "MANIFEST.csv is missing."

    manifest = pd.read_csv(manifest_path, dtype=str, encoding="utf-8")
    if manifest.empty:
        return False, 1, "MANIFEST.csv has no entries."

    if verify_manifest(manifest_path):
        return (
            True,
            0,
            f"Verified {len(manifest)} raw snapshot entries in MANIFEST.csv (exact byte SHA-256 match).",
        )

    # Check if mismatch is strictly due to LF/CRLF line-ending conversion (e.g., GitHub ZIP download)
    raw_dir = manifest_path.parent
    real_failures = 0
    crlf_only_matches = 0
    for _, row in manifest.iterrows():
        target = raw_dir / str(row["file"])
        expected = str(row["sha256"]).strip().lower()
        if not target.exists():
            real_failures += 1
            continue
        raw_bytes = target.read_bytes()
        exact = hashlib.sha256(raw_bytes).hexdigest()
        if exact == expected:
            continue
        lf_bytes = raw_bytes.replace(b"\r\n", b"\n")
        crlf_bytes = lf_bytes.replace(b"\n", b"\r\n")
        if (
            hashlib.sha256(lf_bytes).hexdigest() == expected
            or hashlib.sha256(crlf_bytes).hexdigest() == expected
        ):
            crlf_only_matches += 1
        else:
            real_failures += 1

    if real_failures == 0 and crlf_only_matches > 0:
        return (
            True,
            0,
            (
                f"Verified {len(manifest)} raw snapshot entries in MANIFEST.csv "
                f"({crlf_only_matches} matched after CRLF/LF line-ending normalization from ZIP download; "
                "no content altered)."
            ),
        )
    return (
        False,
        real_failures,
        f"{real_failures} raw file(s) failed SHA-256 verification against MANIFEST.csv.",
    )


@dataclass
class ValidationCheck:
    name: str
    passed: bool
    failing_rows: int
    details: str


def _resolve(project_root: Path, relative_path: str) -> Path:
    path = Path(relative_path)
    return path if path.is_absolute() else project_root / path


def _safe_read_csv(path: Path, **kwargs: Any) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size <= 2:
        return pd.DataFrame()
    return pd.read_csv(path, **kwargs)


def run_validation_checks(cfg: dict[str, Any], project_root: Path) -> list[ValidationCheck]:
    """Execute all Project 11 validation checks and return structured results."""
    paths = cfg["paths"]
    vcfg = cfg.get("validation", {})

    min_year = int(vcfg.get("min_release_year", 1895))
    max_year = int(vcfg.get("max_release_year", 2026))
    allowed_precisions = set(vcfg.get("allowed_date_precisions", ["day", "year", "unknown"]))
    allowed_statuses = set(vcfg.get("allowed_match_statuses", ["accepted", "review", "unmatched"]))
    min_figures = int(vcfg.get("required_figures_min", 5))

    manifest_path = _resolve(project_root, paths["manifest_file"])
    raw_dir = _resolve(project_root, paths["raw_folder"])
    rejected_dir = _resolve(project_root, paths["rejected_folder"])
    figures_dir = _resolve(project_root, paths["figures_folder"])
    reports_dir = figures_dir.parent

    films_path = _resolve(project_root, paths.get("final_films_file", "data/final/films.csv"))
    film_person_path = _resolve(project_root, paths.get("final_film_person_file", "data/final/film_person.csv"))
    pageviews_path = _resolve(project_root, paths["pageviews_file"])
    review_path = _resolve(project_root, paths.get("final_title_match_review_file", "data/final/title_match_review.csv"))
    dict_path = _resolve(project_root, paths.get("data_dictionary_file", "data/final/data_dictionary.csv"))

    films = _safe_read_csv(films_path, encoding="utf-8")
    film_person = _safe_read_csv(film_person_path, dtype=str, encoding="utf-8")
    pageviews = _safe_read_csv(pageviews_path, dtype={"timestamp_utc": str}, encoding="utf-8")
    review = _safe_read_csv(review_path, dtype=str, encoding="utf-8")
    data_dict = _safe_read_csv(dict_path, dtype=str, encoding="utf-8")

    checks: list[ValidationCheck] = []

    # Check 1: Manifest SHA-256 hash integrity
    manifest_ok, manifest_fail_rows, manifest_msg = check_manifest_integrity(manifest_path)
    checks.append(
        ValidationCheck(
            name="manifest_sha256_integrity",
            passed=manifest_ok,
            failing_rows=manifest_fail_rows,
            details=manifest_msg,
        )
    )

    # Check 2: Unique, well-formed Wikidata film IDs
    if films.empty or "film_id" not in films.columns:
        bad_ids = 1
    else:
        ids = films["film_id"].astype("string").str.strip()
        malformed = ids.isna() | ~ids.str.fullmatch(r"Q\d+")
        dups = ids.duplicated(keep=False)
        bad_ids = int((malformed | dups).sum())
    checks.append(
        ValidationCheck(
            name="unique_film_ids",
            passed=bad_ids == 0 and not films.empty,
            failing_rows=bad_ids,
            details=f"Checked {len(films):,} published films for non-null, unique Q-ID format (`^Q\\d+$`).",
        )
    )

    # Check 3: Release years in realistic range [min_year, max_year]
    if films.empty or "release_year" not in films.columns:
        bad_years = 1
    else:
        yrs = pd.to_numeric(films["release_year"], errors="coerce")
        non_null_yrs = yrs.dropna()
        out_of_range = ~non_null_yrs.between(min_year, max_year)
        bad_years = int(out_of_range.sum())
    checks.append(
        ValidationCheck(
            name="release_year_realistic_range",
            passed=bad_years == 0 and not films.empty,
            failing_rows=bad_years,
            details=f"Verified all non-null release_year values fall within [{min_year}, {max_year}].",
        )
    )

    # Check 4: Valid date precision and UTC timestamp format
    if films.empty or "date_precision" not in films.columns:
        bad_dates = 1
    else:
        bad_prec = ~films["date_precision"].astype(str).isin(allowed_precisions)
        raw_dates = films["release_date_utc"].dropna()
        parsed_utc = pd.to_datetime(raw_dates, utc=True, errors="coerce")
        unparseable = int(parsed_utc.isna().sum())
        bad_dates = int(bad_prec.sum()) + unparseable
    checks.append(
        ValidationCheck(
            name="valid_date_precision_and_utc",
            passed=bad_dates == 0 and not films.empty,
            failing_rows=bad_dates,
            details=f"Verified date_precision in {sorted(allowed_precisions)} and all non-null release_date_utc parse in UTC.",
        )
    )

    # Check 5: Every matched film has a page-view record or an explicit reason
    if films.empty or "wiki_matched" not in films.columns:
        bad_pv = 1
        matched_count = 0
    else:
        matched = films[films["wiki_matched"].astype(str).str.lower().isin(["true", "1"])]
        matched_count = len(matched)
        has_views = pd.to_numeric(matched["total_pageviews"], errors="coerce").notna() & (
            pd.to_numeric(matched["pageview_months"], errors="coerce").fillna(0) > 0
        )
        has_reason = matched["pageview_status"].notna() & (
            matched["pageview_status"].astype(str).str.strip() != ""
        )
        pv_ids = set(pageviews["film_id"].dropna().astype(str)) if not pageviews.empty and "film_id" in pageviews.columns else set()
        in_pv_table = matched["film_id"].astype(str).isin(pv_ids)
        bad_pv = int((~(has_views | has_reason) | ~in_pv_table).sum())
    checks.append(
        ValidationCheck(
            name="matched_films_pageview_or_reason",
            passed=bad_pv == 0 and matched_count > 0,
            failing_rows=bad_pv,
            details=f"Verified all {matched_count} matched films appear in page_views.csv with either views or an explicit status reason.",
        )
    )

    # Check 6: Raw-to-final row reconciliation (Wikidata unique films + Wikipedia cleaned/rejected)
    wikidata_files = sorted(raw_dir.glob("wikidata_films_*.csv"))
    reconcile_failures = 0
    reconcile_note = ""
    if wikidata_files:
        raw_wd = pd.read_csv(wikidata_files[-1], dtype=str, encoding="utf-8")
        raw_unique_films = int(raw_wd["film"].map(extract_wikidata_qid).replace("", pd.NA).dropna().nunique())
        diff_wd = abs(raw_unique_films - len(films))
        reconcile_failures += diff_wd

        wiki_cleaned = _safe_read_csv(_resolve(project_root, paths["cleaned_data_file"]), dtype=str, encoding="utf-8")
        wiki_rejected = _safe_read_csv(rejected_dir / "rejected_rows.csv", dtype=str, encoding="utf-8")
        diff_wiki = abs((len(wiki_cleaned) + len(wiki_rejected)) - len(review))
        reconcile_failures += diff_wiki
        reconcile_note = (
            f"Wikidata unique films: raw={raw_unique_films} vs final={len(films)} (diff={diff_wd}); "
            f"Wikipedia: cleaned({len(wiki_cleaned)}) + rejected({len(wiki_rejected)}) vs review({len(review)}) (diff={diff_wiki})."
        )
    else:
        reconcile_failures = 1
        reconcile_note = "Wikidata raw snapshot missing."
    checks.append(
        ValidationCheck(
            name="raw_to_final_row_reconciliation",
            passed=reconcile_failures == 0,
            failing_rows=reconcile_failures,
            details=reconcile_note,
        )
    )

    # Check 7: Referential integrity of film_person.csv
    if film_person.empty or films.empty:
        bad_fp = 1
    else:
        valid_ids = set(films["film_id"].astype(str))
        orphan_ids = ~film_person["film_id"].astype(str).isin(valid_ids)
        bad_roles = ~film_person["role"].astype(str).isin({"director", "cast"})
        empty_names = film_person["person_name"].isna() | (film_person["person_name"].astype(str).str.strip() == "")
        bad_fp = int((orphan_ids | bad_roles | empty_names).sum())
    checks.append(
        ValidationCheck(
            name="film_person_referential_integrity",
            passed=bad_fp == 0 and not film_person.empty,
            failing_rows=bad_fp,
            details=f"Verified all {len(film_person):,} film-person links reference valid film_id, role in {{director, cast}}, and non-empty names.",
        )
    )

    # Check 8: Title match review validity (valid status, score bounds, no duplicate accepted film_id)
    if review.empty:
        bad_review = 1
    else:
        bad_status = ~review["match_status"].astype(str).isin(allowed_statuses)
        scores = pd.to_numeric(review["best_score"], errors="coerce")
        bad_score = scores.isna() | ~scores.between(0, 100)
        accepted_rows = review[review["match_status"].eq("accepted")]
        dup_accepted = int(accepted_rows["film_id"].duplicated(keep=False).sum())
        bad_review = int((bad_status | bad_score).sum()) + dup_accepted
    checks.append(
        ValidationCheck(
            name="title_match_review_validity",
            passed=bad_review == 0 and not review.empty,
            failing_rows=bad_review,
            details=f"Verified {len(review)} review rows have valid match_status, score in [0, 100], and unique accepted film_id.",
        )
    )

    # Check 9: Published deliverables and data dictionary completeness
    expected_tables = {
        "films.csv": films,
        "film_person.csv": film_person,
        "page_views.csv": pageviews,
        "title_match_review.csv": review,
    }
    missing_dict_entries = 0
    if data_dict.empty or not {"table", "column"}.issubset(data_dict.columns):
        missing_dict_entries = sum(len(df.columns) for df in expected_tables.values()) or 1
    else:
        documented = set(zip(data_dict["table"].astype(str), data_dict["column"].astype(str)))
        for tname, df in expected_tables.items():
            if df.empty:
                missing_dict_entries += 1
                continue
            for col in df.columns:
                if (tname, col) not in documented:
                    missing_dict_entries += 1
    checks.append(
        ValidationCheck(
            name="published_tables_and_data_dictionary",
            passed=missing_dict_entries == 0,
            failing_rows=missing_dict_entries,
            details=f"Verified all 4 published CSVs exist and all {len(data_dict)} columns are documented in data_dictionary.csv.",
        )
    )

    # Check 10: Required reports and figures present
    required_reports = [
        reports_dir / "source_evaluation.md",
        reports_dir / "data_quality_report.md",
        reports_dir / "cleaning_changelog.csv",
        reports_dir / "integration_report.md",
        reports_dir / "visualization_notes.md",
    ]
    missing_reports = [p.name for p in required_reports if not p.exists() or p.stat().st_size == 0]
    fig_files = sorted(figures_dir.glob("fig[1-6]_*.png")) if figures_dir.exists() else []
    fig_shortfall = max(0, min_figures - len(fig_files))
    total_missing = len(missing_reports) + fig_shortfall
    checks.append(
        ValidationCheck(
            name="required_reports_and_figures",
            passed=total_missing == 0,
            failing_rows=total_missing,
            details=(
                f"Found {len(fig_files)} numbered pipeline figures (min={min_figures}) and "
                f"{len(required_reports) - len(missing_reports)}/{len(required_reports)} required reports."
            ),
        )
    )

    # Check 11: Pinned dependency versions in requirements.txt
    req_path = project_root / "requirements.txt"
    unpinned_reqs = 0
    total_reqs = 0
    if not req_path.exists():
        unpinned_reqs = 1
    else:
        for raw_line in req_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            total_reqs += 1
            if not re.match(r"^[A-Za-z0-9_.-]+==[^\s]+$", line):
                unpinned_reqs += 1
    checks.append(
        ValidationCheck(
            name="requirements_pinned_versions",
            passed=unpinned_reqs == 0 and total_reqs > 0,
            failing_rows=unpinned_reqs,
            details=f"Verified all {total_reqs} packages in requirements.txt use exact `==` version pins.",
        )
    )

    # Check 12: Pipeline log uses consistent UTC timestamps
    log_path = _resolve(project_root, paths["log_file"])
    bad_log_lines = 0
    total_log_lines = 0
    utc_line_re = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2} UTC \| ")
    if not log_path.exists() or log_path.stat().st_size == 0:
        bad_log_lines = 1
    else:
        for raw_line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw_line.strip():
                continue
            total_log_lines += 1
            if not utc_line_re.match(raw_line):
                bad_log_lines += 1
    checks.append(
        ValidationCheck(
            name="pipeline_log_utc_timestamps",
            passed=bad_log_lines == 0 and total_log_lines > 0,
            failing_rows=bad_log_lines,
            details=f"Verified all {total_log_lines} entries in logs/pipeline.log follow the unified UTC timestamp format.",
        )
    )

    # Check 13: README.md contains all 8 required course template sections
    readme_path = project_root / "README.md"
    required_sections = [
        "1. Question",
        "2. Sources",
        "3. How to Run",
        "4. Row Counts",
        "5. Key Cleaning Decisions",
        "6. Figures",
        "7. Limitations",
        "8. Team Roles",
    ]
    missing_sections = []
    if not readme_path.exists():
        missing_sections = list(required_sections)
    else:
        readme_text = readme_path.read_text(encoding="utf-8").lower()
        for sec in required_sections:
            if sec.lower() not in readme_text:
                missing_sections.append(sec)
    checks.append(
        ValidationCheck(
            name="readme_required_sections",
            passed=len(missing_sections) == 0,
            failing_rows=len(missing_sections),
            details=(
                f"Verified {len(required_sections) - len(missing_sections)}/{len(required_sections)} "
                "required sections are present in README.md."
            ),
        )
    )

    for chk in checks:
        level = logging.INFO if chk.passed else logging.WARNING
        logger.log(
            level,
            "VALIDATION [%s] %s (failing_rows=%d): %s",
            "PASS" if chk.passed else "FAIL",
            chk.name,
            chk.failing_rows,
            chk.details,
        )

    return checks


def write_validation_report(checks: list[ValidationCheck], report_path: Path) -> Path:
    """Write ``reports/validation_report.md`` with pass/fail summary and check table."""
    passed_count = sum(1 for c in checks if c.passed)
    failed_count = len(checks) - passed_count
    generated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    lines = [
        "# Validation Report",
        "",
        f"- Generated (UTC): `{generated_utc}`",
        f"- Total checks: **{len(checks)}**",
        f"- Passed: **{passed_count}**",
        f"- Failed: **{failed_count}**",
        "",
        "## Check Results",
        "",
        "| Check Name | Passed | Failing Rows | Details |",
        "| --- | :---: | ---: | --- |",
    ]
    for chk in checks:
        status = "PASS" if chk.passed else "FAIL"
        lines.append(f"| `{chk.name}` | {status} | {chk.failing_rows} | {chk.details} |")

    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- All checks run automatically offline against saved raw snapshots, interim tables, and published files in `data/final/`.",
            "- When Wikimedia Pageviews raw snapshots are fetched by Role 2 (`--fetch`), `matched_films_pageview_or_reason` automatically validates numeric monthly view totals; otherwise it verifies that every matched film carries an explicit `pageview_status` reason.",
            "",
        ]
    )

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Wrote validation report to %s (%d/%d passed).", report_path, passed_count, len(checks))
    return report_path


if __name__ == "__main__":
    import yaml

    with (PROJECT_ROOT / "config.yaml").open("r", encoding="utf-8") as _f:
        _cfg = yaml.safe_load(_f) or {}
    _checks = run_validation_checks(_cfg, PROJECT_ROOT)
    _report = _resolve(PROJECT_ROOT, _cfg["paths"].get("validation_report", "reports/validation_report.md"))
    write_validation_report(_checks, _report)
    _passed = sum(1 for c in _checks if c.passed)
    _failed = len(_checks) - _passed
    for _c in _checks:
        print(f"[{'PASS' if _c.passed else 'FAIL'}] {_c.name} (failing_rows={_c.failing_rows}): {_c.details}")
    print(f"\nValidation summary: {_passed}/{len(_checks)} checks passed ({_failed} failed).")
    if _failed:
        sys.exit(1)

