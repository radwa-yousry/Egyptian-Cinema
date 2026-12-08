# Data quality report

This report is generated from local saved files. No live source is queried.

## Raw row counts by source

| Source | Raw rows recorded in manifest |
| --- | ---: |
| wikidata | 3840 |

## Profiles

### Wikidata

Rows: 3840
Columns: 7
Duplicate rows: 0
ID column: not detected

| Column | Missing | Missing (%) | Unique |
| --- | ---: | ---: | ---: |
| film | 0 | 0.00 | 3139 |
| filmLabel | 0 | 0.00 | 3118 |
| releaseDate | 314 | 8.18 | 1512 |
| genre | 2166 | 56.41 | 64 |
| genreLabel | 2166 | 56.41 | 64 |
| director | 742 | 19.32 | 446 |
| directorLabel | 742 | 19.32 | 445 |

## Wikidata analysis

- Unique films: 3139
- Films with more than one row: 292
- Maximum rows for one film: 100
- Release date range: 1923-01-01 to 2026-11-25
- Valid release dates: 3526
- Year-only dates (January 1 at midnight): 1419 of 3526 (40.24%)
- Distinct titles that are only a Q-number: 27
- Rows with a Q-number-only title: 30
- Q-number-only titles: Q100265111, Q100265346, Q106719358, Q125927264, Q13141939, Q131746548, Q131752905, Q132775118, Q132819843, Q132820587, Q132860927, Q134435032, Q135293768, Q136644016, Q137809979, Q140298557, Q15271047, Q18070506, Q20495010, Q25633377, Q3324474, Q56419261, Q71421636, Q88874318, Q94838258, Q95160818, Q99981768
- Cleaned comparison file: not found; after-cleaning figures are pending

## Figures

- Missing values before and after cleaning (after pending): ![Missing values before and after cleaning (after pending)](figures/missing_values_before_after.png)
- Release year before and after cleaning (after pending): ![Release year before and after cleaning (after pending)](figures/release_year_before_after.png)

## Reconciliation

This Files and profiling stage analyzes the Wikidata CSV only. The cleaned comparison file is not present, so the figures show the raw distribution and mark the after-cleaning comparison as pending.
