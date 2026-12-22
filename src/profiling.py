"""Create simple DataFrame profiles, figures, and a generated quality report."""

import logging
from pathlib import Path

import pandas as pd


def find_id_column(df):
    """Choose a likely ID column by its column name."""
    for column_name in df.columns:
        normalized_name = str(column_name).strip().lower().replace("_", "")
        if normalized_name == "id" or normalized_name.endswith("id"):
            return column_name
    return None


def profile(df, name, id_column=None):
    """Return row, column, missingness, duplicate, numeric, and unique counts."""
    if id_column is None:
        id_column = find_id_column(df)

    column_profiles = {}
    unique_values = {}
    numeric_statistics = {}

    # Calculate missing and distinct values separately for every column.
    for column_name in df.columns:
        missing_count = int(df[column_name].isna().sum())
        if len(df) == 0:
            missing_percent = 0.0
        else:
            missing_percent = float(df[column_name].isna().mean() * 100)
        distinct_count = int(df[column_name].nunique(dropna=True))

        column_profiles[str(column_name)] = {
            "missing_count": missing_count,
            "missing_percent": missing_percent,
            "unique_count": distinct_count,
        }
        unique_values[str(column_name)] = distinct_count

        # Numeric summaries are included only when pandas sees numeric values.
        if pd.api.types.is_numeric_dtype(df[column_name]):
            numeric_statistics[str(column_name)] = {
                "min": df[column_name].min(),
                "max": df[column_name].max(),
                "mean": df[column_name].mean(),
            }

    # Count repeated non-missing values in the selected ID column.
    duplicate_id_values = None
    if id_column is not None and id_column in df.columns:
        non_missing_ids = df[id_column].dropna()
        duplicate_id_values = int(non_missing_ids.duplicated().sum())

    return {
        "name": name,
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": column_profiles,
        "duplicate_rows": int(df.duplicated().sum()),
        "id_column": id_column,
        "duplicate_id_values": duplicate_id_values,
        "numeric_statistics": numeric_statistics,
        "unique_values": unique_values,
    }


def missing_percentages(df):
    """Return the percentage of missing entries in each column."""
    if len(df) == 0:
        raise ValueError("Cannot plot missingness for a DataFrame with no rows.")
    return df.isna().mean() * 100


def make_raw_missing_figure(raw_df, path):
    """Plot sorted missing percentages for one raw source."""
    missing = missing_percentages(raw_df).sort_values()
    axis = missing.plot.barh(figsize=(9, max(4, len(missing) * 0.35)))
    axis.set_title("Raw Wikidata missing values")
    axis.set_xlabel("Missing values (%)")
    axis.set_ylabel("Column")
    figure = axis.get_figure()
    figure.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path)
    figure.clear()
    logging.info("Saved raw missingness figure: %s", path)
    return path


def make_raw_release_year_figure(raw_df, path):
    """Plot a histogram of parsed release years in the raw Wikidata snapshot."""
    if "releaseDate" not in raw_df.columns:
        raise ValueError("Raw Wikidata data does not contain releaseDate.")
    dates = pd.to_datetime(raw_df["releaseDate"], errors="coerce", utc=True)
    years = dates.dt.year.dropna()
    if years.empty:
        raise ValueError("Raw Wikidata data has no usable release years.")
    axis = years.plot.hist(bins=10)
    axis.set_title("Raw Wikidata release year distribution")
    axis.set_xlabel("Release year")
    axis.set_ylabel("Number of rows (count)")
    figure = axis.get_figure()
    figure.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path)
    figure.clear()
    logging.info("Saved raw release-year figure: %s", path)
    return path


def format_profile(profile_data):
    """Turn one profile dictionary into readable Markdown lines."""
    lines = []
    lines.append("Rows: " + str(profile_data["row_count"]))
    lines.append("Columns: " + str(profile_data["column_count"]))
    lines.append("Duplicate rows: " + str(profile_data["duplicate_rows"]))

    id_column = profile_data["id_column"]
    if id_column is None:
        lines.append("ID column: not detected")
    else:
        lines.append(
            "Duplicate values in ID column "
            + str(id_column)
            + ": "
            + str(profile_data["duplicate_id_values"])
        )

    lines.append("")
    lines.append("| Column | Missing | Missing (%) | Unique |")
    lines.append("| --- | ---: | ---: | ---: |")
    for column_name, column_data in profile_data["columns"].items():
        lines.append(
            "| "
            + str(column_name)
            + " | "
            + str(column_data["missing_count"])
            + " | "
            + format(column_data["missing_percent"], ".2f")
            + " | "
            + str(column_data["unique_count"])
            + " |"
        )

    numeric_statistics = profile_data["numeric_statistics"]
    if numeric_statistics:
        lines.append("")
        lines.append("| Numeric column | Minimum | Maximum | Mean |")
        lines.append("| --- | ---: | ---: | ---: |")
        for column_name, statistics in numeric_statistics.items():
            lines.append(
                "| "
                + column_name
                + " | "
                + str(statistics["min"])
                + " | "
                + str(statistics["max"])
                + " | "
                + format(statistics["mean"], ".2f")
                + " |"
            )

    return lines


def write_source_evaluation(source_urls, path):
    """Write a text-only evaluation of the three project sources."""
    path = Path(path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as report_file:
            existing_lines = report_file.readlines()

        source_url_by_heading = {
            "Wikipedia film lists": source_urls.get(
                "wikipedia_films",
                "URL not configured",
            ),
            "Wikidata CSV": source_urls.get(
                "wikidata_query_service",
                "URL not configured",
            ),
            "Wikimedia pageviews API": source_urls.get(
                "pageviews_api",
                "URL not configured",
            ),
        }
        current_heading = None
        updated_lines = []
        for line in existing_lines:
            if line.startswith("## "):
                current_heading = line[3:].strip()
            if line.startswith("- URL: ") and current_heading in source_url_by_heading:
                line = "- URL: " + str(source_url_by_heading[current_heading]) + "\n"
            updated_lines.append(line)

        with open(path, "w", encoding="utf-8") as report_file:
            report_file.writelines(updated_lines)
        logging.info("Updated source URLs without replacing judgments: %s", path)
        return path

    lines = [
        "# Source evaluation",
        "",
        "This is a text-only evaluation. No Wikipedia or pageviews requests are "
        "made by the Files and profiling stage.",
        "",
        "## Wikipedia film lists",
        "",
        "- URL: " + str(source_urls.get("wikipedia_films", "URL not configured")),
        "- Reliability: Medium. Wikipedia is collaboratively maintained and "
        "entries may be cited, but completeness and accuracy vary by page.",
        "- Readability: High for people; medium for code because HTML tables, "
        "footnotes, and markup can change.",
        "- Cleanliness: Medium-low. Titles, footnotes, missing fields, and row "
        "formats need validation before analysis.",
        "- Longevity: Pages are likely to remain available, but their contents, "
        "markup, or locations can change.",
        "",
        "## Wikidata CSV",
        "",
        "- URL: " + str(source_urls.get("wikidata_query_service", "URL not configured")),
        "- Reliability: Medium. Wikidata is community-maintained; claim "
        "coverage and accuracy vary, although individual claims may have sources.",
        "- Readability: High for software because the query result is CSV; "
        "entity identifiers and SPARQL property meanings require interpretation.",
        "- Cleanliness: Mixed. Structured columns are convenient, but optional "
        "claims can be missing and multiple claims can produce multiple rows "
        "for one film.",
        "- Longevity: Items and claims can be edited or merged, and endpoint "
        "behavior can change. Keeping the query and dated CSV snapshot supports "
        "reproducibility.",
        "",
        "## Wikimedia pageviews API",
        "",
        "- URL: " + str(source_urls.get("pageviews_api", "URL not configured")),
        "- Reliability: High for the API's reported pageview counts, but low "
        "as a proxy for film popularity because it measures article visits.",
        "- Readability: Medium-high for code because responses are structured "
        "JSON with monthly records.",
        "- Cleanliness: Medium-high for returned records; article title "
        "matching and missing or renamed pages can cause gaps or 404 responses.",
        "- Longevity: The versioned API, response fields, history, and metric "
        "definitions may change; articles can also be renamed or removed.",
        "",
    ]

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as report_file:
        report_file.write("\n".join(lines))
    logging.info("Wrote source evaluation: %s", path)
    return path


def write_data_quality_report(
    profiles,
    manifest_rows_by_source,
    figure_links,
    path,
    additional_metrics=None,
):
    """Write measured profiles, row totals, and source-specific metrics."""
    lines = [
        "# Data quality report",
        "",
        "This report is generated from local saved files. No live source is queried.",
        "",
        "## Raw row counts by source",
        "",
        "| Source | Measured rows | Manifest rows | Units |",
        "| --- | ---: | ---: | --- |",
    ]

    source_units = {
        "wikidata": "records",
        "wikipedia": "HTML table rows",
        "pageviews": "article-month rows; manifest counts articles",
    }
    for source_name in ("wikidata", "wikipedia", "pageviews"):
        measured = profiles[source_name]["row_count"] if source_name in profiles else "not available"
        manifest_rows = manifest_rows_by_source.get(source_name, 0)
        if source_name == "wikipedia" and manifest_rows == 0:
            manifest_label = "0 (or empty; not recorded)"
        elif source_name == "pageviews" and manifest_rows == 0:
            manifest_label = "0 (no recorded count)"
        else:
            manifest_label = str(manifest_rows)
        lines.append(
            "| " + source_name + " | " + str(measured) + " | "
            + manifest_label + " | " + source_units[source_name] + " |"
        )

    lines.extend(["", "## Profiles", ""])
    for source_name in profiles:
        lines.append("### " + source_name.replace("_", " ").title())
        lines.append("")
        lines.extend(format_profile(profiles[source_name]))
        lines.append("")

    if "wikipedia" not in profiles:
        lines.extend(["### Wikipedia", "", "Snapshot not available yet", ""])
    if "pageviews" not in profiles:
        lines.extend(["### Page Views", "", "Snapshot not available yet", ""])

    if additional_metrics:
        lines.extend(["## Wikidata analysis", ""])
        for label, value in additional_metrics.items():
            lines.append("- " + str(label) + ": " + str(value))
        lines.append("")

    lines.extend(["## Figures", ""])
    if figure_links:
        for figure_label, relative_link in figure_links.items():
            lines.append("- " + figure_label + ": ![" + figure_label + "](" + relative_link + ")")
    else:
        lines.append("No profiling figures were created.")

    lines.extend(["", "## Reconciliation", ""])
    wikidata_profile = profiles.get("wikidata")
    if wikidata_profile is not None:
        raw_rows = wikidata_profile["row_count"]
        unique_films = (
            additional_metrics.get("Unique films", 0)
            if additional_metrics
            else 0
        )
        repeated_rows = raw_rows - int(unique_films)
        lines.append("- Raw Wikidata rows: " + str(raw_rows))
        lines.append("- Unique films: " + str(unique_films))
        lines.append("- Difference (repeated rows for the same film): " + str(repeated_rows))
    else:
        lines.append("- Wikidata snapshot not available")
    lines.append("")

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as report_file:
        report_file.write("\n".join(lines))
    logging.info("Wrote data quality report: %s", path)
    return path
