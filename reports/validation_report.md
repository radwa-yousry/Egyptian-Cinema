# Validation Report

- Generated (UTC): `2026-12-23T16:11:10Z`
- Total checks: **13**
- Passed: **13**
- Failed: **0**

## Check Results

| Check Name | Passed | Failing Rows | Details |
| --- | :---: | ---: | --- |
| `manifest_sha256_integrity` | PASS | 0 | Verified 14 raw snapshot entries in MANIFEST.csv (exact byte SHA-256 match). |
| `unique_film_ids` | PASS | 0 | Checked 3,139 published films for non-null, unique Q-ID format (`^Q\d+$`). |
| `release_year_realistic_range` | PASS | 0 | Verified all non-null release_year values fall within [1895, 2026]. |
| `valid_date_precision_and_utc` | PASS | 0 | Verified date_precision in ['day', 'unknown', 'year'] and all non-null release_date_utc parse in UTC. |
| `matched_films_pageview_or_reason` | PASS | 0 | Verified all 33 matched films appear in page_views.csv with either views or an explicit status reason. |
| `raw_to_final_row_reconciliation` | PASS | 0 | Wikidata unique films: raw=3139 vs final=3139 (diff=0); Wikipedia: cleaned(39) + rejected(0) vs review(39) (diff=0). |
| `film_person_referential_integrity` | PASS | 0 | Verified all 2,562 film-person links reference valid film_id, role in {director, cast}, and non-empty names. |
| `title_match_review_validity` | PASS | 0 | Verified 39 review rows have valid match_status, score in [0, 100], and unique accepted film_id. |
| `published_tables_and_data_dictionary` | PASS | 0 | Verified all 4 published CSVs exist and all 48 columns are documented in data_dictionary.csv. |
| `required_reports_and_figures` | PASS | 0 | Found 6 numbered pipeline figures (min=6) and 5/5 required reports. |
| `requirements_pinned_versions` | PASS | 0 | Verified all 7 packages in requirements.txt use exact `==` version pins. |
| `pipeline_log_utc_timestamps` | PASS | 0 | Verified all 99 entries in logs/pipeline.log follow the unified UTC timestamp format. |
| `readme_required_sections` | PASS | 0 | Verified 8/8 required sections are present in README.md. |

## Notes

- All checks run automatically offline against saved raw snapshots, interim tables, and published files in `data/final/`.
- When Wikimedia Pageviews raw snapshots are fetched by Role 2 (`--fetch`), `matched_films_pageview_or_reason` automatically validates numeric monthly view totals; otherwise it verifies that every matched film carries an explicit `pageview_status` reason.
