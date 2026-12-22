"""Run the offline Wikidata-only files, profiling, and report stage."""

import csv
import logging
from pathlib import Path

import pandas as pd
import yaml

from src.profiling import (
    make_raw_missing_figure,
    make_raw_release_year_figure,
    profile,
    write_data_quality_report,
    write_source_evaluation,
)
from src.raw_snapshot import (
    setup_logging,
    verify_manifest,
)
from src.read_files import read_saved_sources, read_wikidata_csv


PROJECT_ROOT = Path(__file__).resolve().parent


def load_config(config_path):
    """Read project settings from the YAML configuration file."""
    with open(config_path, "r", encoding="utf-8") as config_file:
        return yaml.safe_load(config_file)


def project_path(relative_path):
    """Turn a project-relative path into an absolute path."""
    return PROJECT_ROOT / relative_path


def read_manifest_row_totals(manifest_path):
    """Parse manifest row counts safely for Wikidata, Wikipedia, and pageviews."""
    row_totals = {"wikidata": 0, "wikipedia": 0, "pageviews": 0}
    if not manifest_path.exists():
        return row_totals

    with open(manifest_path, "r", encoding="utf-8", newline="") as manifest_file:
        reader = csv.DictReader(manifest_file)
        for row in reader:
            file_name = Path(row["file"]).name.lower()
            raw_rows = str(row.get("rows") or "").strip()
            try:
                parsed_rows = int(float(raw_rows)) if raw_rows else 0
            except (TypeError, ValueError):
                parsed_rows = 0

            if file_name.startswith("wikidata") and file_name.endswith(".csv"):
                row_totals["wikidata"] += parsed_rows
            elif "_list_of_egyptian_films_of_" in file_name and file_name.endswith(".html"):
                row_totals["wikipedia"] += parsed_rows
            elif file_name.startswith("pageviews") and file_name.endswith(".json"):
                row_totals["pageviews"] += parsed_rows

    return row_totals


def write_profile_csvs(profiles, profiling_folder):
    """Write a measured per-column profile CSV for each available source."""
    output_names = {
        "wikidata": "wikidata_profile.csv",
        "wikipedia": "wikipedia_profile.csv",
        "pageviews": "pageviews_profile.csv",
    }
    columns = [
        "source",
        "row_count",
        "column_count",
        "duplicate_rows",
        "id_column",
        "duplicate_id_values",
        "column",
        "missing_count",
        "missing_percent",
        "unique_count",
        "numeric_min",
        "numeric_max",
        "numeric_mean",
    ]
    profiling_folder = Path(profiling_folder)
    profiling_folder.mkdir(parents=True, exist_ok=True)
    written_paths = []

    for source_name, output_name in output_names.items():
        if source_name not in profiles:
            continue
        source_profile = profiles[source_name]
        output_path = profiling_folder / output_name
        with open(output_path, "w", encoding="utf-8", newline="") as output_file:
            writer = csv.DictWriter(
                output_file,
                fieldnames=columns,
                lineterminator="\r\n",
            )
            writer.writeheader()
            for column_name, column_profile in source_profile["columns"].items():
                numeric = source_profile["numeric_statistics"].get(column_name, {})
                writer.writerow(
                    {
                        "source": source_name,
                        "row_count": source_profile["row_count"],
                        "column_count": source_profile["column_count"],
                        "duplicate_rows": source_profile["duplicate_rows"],
                        "id_column": source_profile["id_column"] or "",
                        "duplicate_id_values": (
                            source_profile["duplicate_id_values"]
                            if source_profile["duplicate_id_values"] is not None
                            else ""
                        ),
                        "column": column_name,
                        "missing_count": column_profile["missing_count"],
                        "missing_percent": column_profile["missing_percent"],
                        "unique_count": column_profile["unique_count"],
                        "numeric_min": numeric.get("min", ""),
                        "numeric_max": numeric.get("max", ""),
                        "numeric_mean": numeric.get("mean", ""),
                    }
                )
        written_paths.append(output_path)
        logging.info("Wrote source profile CSV: %s", output_path)

    return written_paths


def make_available_figures(source_data, figures_folder):
    """Create raw-only Wikidata profiling figures."""
    figure_links = {}
    raw_df = source_data.get("wikidata")
    if raw_df is not None:
        missing_path = figures_folder / "raw_missing_values.png"
        make_raw_missing_figure(raw_df, missing_path)
        figure_links["Raw missing values"] = "figures/" + missing_path.name

        numeric_path = figures_folder / "raw_release_year.png"
        make_raw_release_year_figure(raw_df, numeric_path)
        figure_links["Raw release year"] = "figures/" + numeric_path.name

    return figure_links


def analyze_wikidata(df):
    """Calculate film, date, and label metrics from the loaded Wikidata table."""
    required_columns = {"film", "filmLabel", "releaseDate"}
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        raise ValueError(
            "Wikidata CSV is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    film_counts = df["film"].dropna().value_counts()
    dates = pd.to_datetime(df["releaseDate"], errors="coerce", utc=True)
    valid_dates = dates.dropna()
    year_only_mask = (
        valid_dates.dt.month.eq(1)
        & valid_dates.dt.day.eq(1)
        & valid_dates.dt.hour.eq(0)
        & valid_dates.dt.minute.eq(0)
        & valid_dates.dt.second.eq(0)
    )
    labels = df["filmLabel"].dropna().astype(str)
    q_number_titles = sorted(
        set(labels[labels.str.fullmatch(r"Q\d+")].tolist())
    )
    year_only_count = int(year_only_mask.sum())
    valid_date_count = int(valid_dates.size)
    year_only_share = (
        year_only_count / valid_date_count if valid_date_count else 0.0
    )
    date_range = (
        "{} to {}".format(
            valid_dates.min().strftime("%Y-%m-%d"),
            valid_dates.max().strftime("%Y-%m-%d"),
        )
        if valid_date_count
        else "No valid release dates"
    )
    return {
        "Unique films": int(df["film"].nunique(dropna=True)),
        "Films with more than one row": int((film_counts > 1).sum()),
        "Maximum rows for one film": int(film_counts.max()) if not film_counts.empty else 0,
        "Release date range": date_range,
        "Valid release dates": valid_date_count,
        "Year-only dates (January 1 at midnight)": (
            "{} of {} ({:.2%})".format(
                year_only_count,
                valid_date_count,
                year_only_share,
            )
        ),
        "Distinct titles that are only a Q-number": len(q_number_titles),
        "Rows with a Q-number-only title": int(labels.str.fullmatch(r"Q\d+").sum()),
        "Q-number-only titles": ", ".join(q_number_titles),
    }


def write_wikidata_metrics_csv(metrics, profiling_folder):
    """Save aggregate Wikidata film metrics as a small report CSV."""
    output_path = Path(profiling_folder) / "wikidata_film_metrics.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as output_file:
        writer = csv.writer(output_file, lineterminator="\r\n")
        writer.writerow(["metric", "value"])
        writer.writerows(metrics.items())
    return output_path


def print_wikidata_summary(df, profile_data, metrics):
    """Print the requested actual-data shape, sample, and profile metrics."""
    print("Wikidata CSV shape: {}".format(df.shape))
    print("First 5 rows:")
    sample = df.head(5).to_string(index=False)
    print(sample.encode("ascii", "backslashreplace").decode("ascii"))
    print(
        "Missing values per column: {}".format(
            {
                column: details["missing_count"]
                for column, details in profile_data["columns"].items()
            }
        )
    )
    print("Duplicate rows: {}".format(profile_data["duplicate_rows"]))
    for label, value in metrics.items():
        print("{}: {}".format(label, value))


def run_stage():
    """Verify and profile only the saved Wikidata CSV, without network access."""
    config = load_config(PROJECT_ROOT / "config.yaml")
    paths = config["paths"]
    raw_folder = project_path(paths["raw_folder"])
    manifest_path = project_path(paths["manifest_file"])
    figures_folder = project_path(paths["figures_folder"])

    # Prepare the UTC log before recording stage actions.
    setup_logging(project_path(paths["log_file"]))
    logging.info("Starting the offline files stage.")

    raw_files = [
        path
        for path in raw_folder.rglob("*")
        if path.is_file()
        and path.name != ".gitkeep"
        and path.name != manifest_path.name
        and path.suffix.lower() not in {".sparql"}
    ] if raw_folder.exists() else []
    if not raw_files:
        raise RuntimeError(
            "Files stage cannot run: data/raw/ contains no collected raw data files. "
            "Run `python download_raw.py` first."
        )

    if not manifest_path.exists():
        raise RuntimeError("Files stage cannot run: data/raw/MANIFEST.csv is missing.")
    manifest = pd.read_csv(manifest_path, dtype=str, encoding="utf-8")
    if manifest.empty:
        raise RuntimeError(
            "Files stage cannot run: data/raw/MANIFEST.csv has no data rows."
        )

    # Verify the manifest before using any saved raw data.
    manifest_passed = verify_manifest(manifest_path)
    if not manifest_passed:
        raise RuntimeError("Manifest verification failed; stop before profiling.")

    wikidata_paths = sorted(raw_folder.glob("wikidata_films_*.csv"))
    if len(wikidata_paths) != 1:
        raise RuntimeError(
            "Files stage requires exactly one saved Wikidata CSV; found {}.".format(
                len(wikidata_paths)
            )
        )
    wikidata_df = read_wikidata_csv(wikidata_paths[0])
    source_data = read_saved_sources(raw_folder, raw_folder / "cache")
    source_data["wikidata"] = wikidata_df

    source_profiles = {}
    for source_name in ("wikidata", "wikipedia", "pageviews"):
        source_key = "scraped_lists" if source_name == "wikipedia" else source_name
        source_df = source_data.get(source_key)
        if source_df is None:
            continue
        if source_name == "wikipedia":
            source_data["wikipedia"] = source_df
        if source_name == "pageviews" and "views" in source_df.columns:
            source_df["views"] = pd.to_numeric(source_df["views"], errors="coerce")
        if source_name == "wikipedia" and "source_year" in source_df.columns:
            source_df["source_year"] = pd.to_numeric(source_df["source_year"], errors="coerce")
        source_profiles[source_name] = profile(source_df, source_name)

    wikidata_profile = source_profiles["wikidata"]
    metrics = analyze_wikidata(wikidata_df)
    print_wikidata_summary(wikidata_df, wikidata_profile, metrics)
    profiling_folder = project_path("reports/profiling")
    profile_paths = write_profile_csvs(source_profiles, profiling_folder)
    profile_paths.append(write_wikidata_metrics_csv(metrics, profiling_folder))
    for profile_path in profile_paths:
        print("Wrote profiling CSV: {}".format(profile_path.relative_to(PROJECT_ROOT)))

    figure_links = make_available_figures(source_data, figures_folder)
    figure_links["Missing values before and after cleaning"] = "figures/fig4_missing_before_after.png"
    figure_links["Release year before and after cleaning"] = "figures/fig5_release_year_before_after.png"

    write_source_evaluation(
        config["source_urls"],
        project_path(paths["source_evaluation_report"]),
    )
    write_data_quality_report(
        source_profiles,
        read_manifest_row_totals(manifest_path),
        figure_links,
        project_path(paths["data_quality_report"]),
        additional_metrics=metrics,
    )
    logging.info("Files stage completed.")


if __name__ == "__main__":
    run_stage()
