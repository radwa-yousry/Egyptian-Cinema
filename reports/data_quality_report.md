# Data quality report

This report is generated from local saved files. No live source is queried.

## Raw row counts by source

| Source | Measured rows | Manifest rows | Units |
| --- | ---: | ---: | --- |
| wikidata | 3840 | 3840 | records |
| wikipedia | 48 | 0 (or empty; not recorded) | HTML table rows |
| pageviews | 1797 | 16 | article-month rows; manifest counts articles |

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

### Wikipedia

Rows: 48
Columns: 6
Duplicate rows: 0
ID column: not detected

| Column | Missing | Missing (%) | Unique |
| --- | ---: | ---: | ---: |
| Title | 9 | 18.75 | 39 |
| Director | 10 | 20.83 | 21 |
| Cast | 10 | 20.83 | 33 |
| Genre | 11 | 22.92 | 18 |
| Notes | 45 | 93.75 | 3 |
| source_year | 0 | 0.00 | 10 |

| Numeric column | Minimum | Maximum | Mean |
| --- | ---: | ---: | ---: |
| source_year | 1990 | 1999 | 1993.85 |

### Pageviews

Rows: 1797
Columns: 8
Duplicate rows: 0
Duplicate values in ID column film_id: 1781

| Column | Missing | Missing (%) | Unique |
| --- | ---: | ---: | ---: |
| film_id | 0 | 0.00 | 16 |
| article_title | 0 | 0.00 | 16 |
| resolved_title | 0 | 0.00 | 16 |
| was_redirected | 0 | 0.00 | 2 |
| status | 0 | 0.00 | 2 |
| retrieved_at_utc | 0 | 0.00 | 1 |
| timestamp | 0 | 0.00 | 138 |
| views | 0 | 0.00 | 665 |

| Numeric column | Minimum | Maximum | Mean |
| --- | ---: | ---: | ---: |
| was_redirected | False | True | 0.31 |
| views | 3 | 2044 | 335.20 |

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

## Figures

- Raw missing values: ![Raw missing values](figures/raw_missing_values.png)
- Raw release year: ![Raw release year](figures/raw_release_year.png)
- Missing values before and after cleaning: ![Missing values before and after cleaning](figures/fig4_missing_before_after.png)
- Release year before and after cleaning: ![Release year before and after cleaning](figures/fig5_release_year_before_after.png)

## Reconciliation

- Raw Wikidata rows: 3840
- Unique films: 3139
- Difference (repeated rows for the same film): 701
