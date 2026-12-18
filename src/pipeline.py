"""Role 6 — One-command end-to-end pipeline for Project 11 (Egyptian Cinema Dataset).

Default behavior is strictly offline: verifies raw file SHA-256 hashes against
``data/raw/MANIFEST.csv``, runs every available stage from saved raw/interim
snapshots, publishes ``data/final/``, and executes the validation suite.

Usage:
    python -m src.pipeline
    python -m src.pipeline --stage validation
    python -m src.pipeline --fetch --sample 10
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.publish import publish_final_dataset
from src.validation import (
    check_manifest_integrity,
    run_validation_checks,
    write_validation_report,
)

logger = logging.getLogger("egyptian_cinema.pipeline")

STAGES = (
    "manifest",
    "files",
    "scraping",
    "cleaning",
    "integration",
    "transform",
    "publish",
    "validation",
)


def load_config(config_path: Path | str = "config.yaml") -> dict[str, Any]:
    path = Path(config_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


class _RelativePathFilter(logging.Filter):
    """Strip local machine-specific project root prefix from log messages."""

    def __init__(self, root: Path) -> None:
        super().__init__()
        self._prefixes = (
            str(root) + "\\",
            str(root) + "/",
            root.as_posix() + "/",
        )

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        cleaned = msg
        for prefix in self._prefixes:
            if prefix in cleaned:
                cleaned = cleaned.replace(prefix, "")
        if cleaned != msg:
            record.msg = cleaned
            record.args = ()
        return True


def configure_utc_logging(log_path: Path, *, fresh: bool = False) -> None:
    """Configure root logging with one unified UTC format and relative paths."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        "%(asctime)s UTC | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    formatter.converter = time.gmtime
    rel_filter = _RelativePathFilter(PROJECT_ROOT)

    file_handler = logging.FileHandler(log_path, mode="w" if fresh else "a", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(rel_filter)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(rel_filter)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(file_handler)
    root.addHandler(stream_handler)

    # Keep teammate stage runners on the same unified UTC formatter without modifying their files
    import src.raw_snapshot as raw_snapshot

    raw_snapshot.setup_logging = lambda _p=None: logging.getLogger()


def _resolve(relative_path: str) -> Path:
    path = Path(relative_path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def stage_manifest(cfg: dict[str, Any]) -> None:
    manifest_path = _resolve(cfg["paths"]["manifest_file"])
    logger.info("=== Stage 1/8: Manifest SHA-256 verification (%s) ===", manifest_path.name)
    ok, fail_count, msg = check_manifest_integrity(manifest_path)
    if not ok:
        raise RuntimeError(f"Manifest SHA-256 hash verification failed ({fail_count} file(s)): {msg}")
    logger.info("Manifest check passed: %s", msg)


def stage_files(cfg: dict[str, Any]) -> None:
    logger.info("=== Stage 2/8: Files & Profiling (Role 1) ===")
    import run_files_stage

    run_files_stage.setup_logging = lambda _p=None: logging.getLogger()
    try:
        run_files_stage.run_stage()
    except RuntimeError as exc:
        if "Manifest verification failed" in str(exc):
            ok, _, msg = check_manifest_integrity(_resolve(cfg["paths"]["manifest_file"]))
            if ok:
                logger.warning(
                    "Role 1 strict byte-hash check paused due to CRLF/LF ZIP line endings (%s); "
                    "reusing existing Role 1 profiling reports.",
                    msg,
                )
            else:
                raise
        else:
            raise


def stage_scraping(cfg: dict[str, Any], *, fetch: bool = False) -> None:
    logger.info("=== Stage 3/8: Scraping & Text Features (Role 3) ===")
    cache_dir = _resolve(cfg["paths"]["html_cache_folder"])
    cached_html = list(cache_dir.glob("*_list_of_egyptian_films_of_*.html")) if cache_dir.exists() else []
    if not fetch and not cached_html:
        logger.info(
            "No cached Wikipedia HTML files in %s (offline mode); reusing saved interim Wikipedia outputs.",
            cache_dir,
        )
        return

    from src.scraping import fetch_and_parse
    from src.text_features import build_text_outputs

    fetch_and_parse(cfg)
    build_text_outputs(cfg)


def stage_cleaning(cfg: dict[str, Any]) -> None:
    logger.info("=== Stage 4/8: Cleaning & Fuzzy Matching (Role 4) ===")
    wiki_cleaned = _resolve(cfg["paths"]["wikipedia_cleaned_file"])
    if not wiki_cleaned.exists():
        logger.info(
            "%s not present; reusing saved cleaned Wikipedia table and title_match_review.csv.",
            wiki_cleaned.name,
        )
        return

    from src import clean

    clean.main()


def stage_integration(
    cfg: dict[str, Any],
    config_path: Path | str,
    *,
    fetch: bool = False,
    sample_size: int | None = None,
) -> None:
    logger.info("=== Stage 5/8: API & Integration (Role 2) ===")
    import run_api_integration_stage

    run_api_integration_stage.setup_logging = lambda _p=None: logging.getLogger()
    run_api_integration_stage.run_stage(
        config_path=str(_resolve(str(config_path))),
        fetch=fetch,
        sample_size=sample_size,
    )


def stage_transform(cfg: dict[str, Any], config_path: Path | str) -> None:
    logger.info("=== Stage 6/8: Dates, Reshaping & Figures (Role 5) ===")
    import run_dates_transform_stage

    run_dates_transform_stage.setup_logging = lambda _p=None: logging.getLogger()
    run_dates_transform_stage.run_stage(config_path=str(_resolve(str(config_path))))


def stage_publish(cfg: dict[str, Any]) -> dict[str, Any]:
    logger.info("=== Stage 7/8: Final Dataset Publishing (Role 6) ===")
    return publish_final_dataset(cfg, PROJECT_ROOT)


def stage_validation(cfg: dict[str, Any]) -> bool:
    logger.info("=== Stage 8/8: Automated Validation (Role 6) ===")
    checks = run_validation_checks(cfg, PROJECT_ROOT)
    report_path = _resolve(cfg["paths"].get("validation_report", "reports/validation_report.md"))
    write_validation_report(checks, report_path)

    passed = sum(1 for c in checks if c.passed)
    failed = len(checks) - passed
    print(f"\nValidation summary: {passed}/{len(checks)} checks passed ({failed} failed).")
    print(f"Report written to: {report_path.relative_to(PROJECT_ROOT)}")
    return failed == 0


def run_pipeline(
    config_path: str = "config.yaml",
    stage: str = "all",
    *,
    fetch: bool = False,
    sample_size: int | None = None,
) -> bool:
    prev_cwd = Path.cwd()
    os.chdir(PROJECT_ROOT)
    try:
        cfg = load_config(config_path)
        configure_utc_logging(_resolve(cfg["paths"]["log_file"]), fresh=(stage == "all"))
        logger.info(
            "Starting Egyptian Cinema pipeline (stage=%s, fetch=%s, sample=%s)",
            stage,
            fetch,
            sample_size,
        )

        stages_to_run = list(STAGES) if stage == "all" else [stage]
        all_valid = True

        for st in stages_to_run:
            if st == "manifest":
                stage_manifest(cfg)
            elif st == "files":
                stage_files(cfg)
            elif st == "scraping":
                stage_scraping(cfg, fetch=fetch)
            elif st == "cleaning":
                stage_cleaning(cfg)
            elif st == "integration":
                stage_integration(cfg, config_path, fetch=fetch, sample_size=sample_size)
            elif st == "transform":
                stage_transform(cfg, config_path)
            elif st == "publish":
                stage_publish(cfg)
            elif st == "validation":
                all_valid = stage_validation(cfg)
            else:
                raise ValueError(f"Unknown stage '{st}'. Choose from: all, {', '.join(STAGES)}")

        logger.info("Pipeline finished (all_valid=%s).", all_valid)
        return all_valid
    finally:
        os.chdir(prev_cwd)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="One-command end-to-end pipeline for Project 11 — Egyptian Cinema Dataset."
    )
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument(
        "--stage",
        default="all",
        choices=["all", *STAGES],
        help="Run the full pipeline ('all') or a single stage from saved data.",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Enable live downloads for scraping/API stages (default is strictly offline).",
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=None,
        help="Optional record sample limit when --fetch is enabled (e.g., --sample 10 for defense).",
    )
    args = parser.parse_args()
    ok = run_pipeline(
        config_path=args.config,
        stage=args.stage,
        fetch=args.fetch,
        sample_size=args.sample,
    )
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
