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


def make_missing_figure(before_df, after_df, path):
    """Save missingness before cleaning, and after cleaning when available."""
    before_missing = missing_percentages(before_df)
    after_missing = (
        missing_percentages(after_df) if after_df is not None else pd.Series(dtype=float)
    )
    all_columns = sorted(set(before_missing.index).union(set(after_missing.index)))
    figure_data = pd.DataFrame(index=all_columns)
    figure_data["Before cleaning"] = before_missing.reindex(all_columns).fillna(100)
    if after_df is not None:
        figure_data["After cleaning"] = after_missing.reindex(all_columns).fillna(100)
    figure_data["sort_value"] = figure_data.mean(axis=1)
    figure_data = figure_data.sort_values("sort_value", ascending=True)
    figure_data = figure_data.drop(columns=["sort_value"])

    axis = figure_data.plot.barh(figsize=(9, max(4, len(all_columns) * 0.35)))
    title = "Missing values before and after cleaning"
    if after_df is None:
        title += " (after cleaning pending)"
    axis.set_title(title)
    axis.set_xlabel("Rows with missing values (%)")
    axis.set_ylabel("Column")
    figure = axis.get_figure()
    figure.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path)
    figure.clear()
    logging.info("Saved missingness figure: %s", path)
    return path


def make_numeric_figure(before_series, after_series, path):
    """Save a numeric histogram before cleaning and after when available."""
    if before_series.dropna().empty:
        raise ValueError("The before-cleaning numeric series has no values.")
    if after_series is not None and after_series.dropna().empty:
        raise ValueError("The after-cleaning numeric series has no values.")

    axis = before_series.dropna().plot.hist(
        bins=10,
        alpha=0.6,
        label="Before cleaning",
    )
    if after_series is not None:
        after_series.dropna().plot.hist(
            bins=10,
            alpha=0.6,
            label="After cleaning",
            ax=axis,
        )
    column_name = before_series.name or "Numeric column"
    title = str(column_name) + " distribution before and after cleaning"
    if after_series is None:
        title += " (after cleaning pending)"
    axis.set_title(title)
    axis.set_xlabel(str(column_name) + " (original units)")
    axis.set_ylabel("Number of rows (count)")
    axis.legend()
    figure = axis.get_figure()
    figure.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path)
    figure.clear()
    logging.info("Saved numeric figure: %s", path)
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
        "| Source | Raw rows recorded in manifest |",
        "| --- | ---: |",
    ]

    # Include source totals directly from the manifest row-count field.
    for source_name, row_total in manifest_rows_by_source.items():
        lines.append("| " + source_name + " | " + str(row_total) + " |")
    if not manifest_rows_by_source:
        lines.append("| No manifest rows yet | 0 |")

    lines.extend(["", "## Profiles", ""])
    for source_name in profiles:
        lines.append("### " + source_name.replace("_", " ").title())
        lines.append("")
        lines.extend(format_profile(profiles[source_name]))
        lines.append("")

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

    lines.extend(
        [
            "",
            "## Reconciliation",
            "",
            "This Files and profiling stage analyzes the Wikidata CSV only. The "
            "cleaned comparison file is not present, so the figures show the raw "
            "distribution and mark the after-cleaning comparison as pending.",
            "",
        ]
    )

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as report_file:
        report_file.write("\n".join(lines))
    logging.info("Wrote data quality report: %s", path)
    return path
