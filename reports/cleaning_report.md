# Role 4 - Cleaning Report

## Input and output
- Wikipedia input rows: 39
- Retained cleaned film rows: 39
- Rejected malformed/duplicate source rows: 0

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
- Accepted: 33
- Review: 0
- Unmatched: 6

Automatic acceptance requires:
- Best title score >= 90
- Score margin over the runner-up >= 15 points
- No duplicate accepted Wikidata ID across Wikipedia records

Review and unmatched records are retained. An unmatched title does not mean the film itself is invalid.

## Output files
- Cleaned data: `data\interim\films_cleaned.csv`
- Match review: `data\interim\title_match_review.csv`
- Manual review decisions (persistent): `data\interim\title_match_manual_decisions.csv`
- Missing-value report: `reports\missing_value_report.csv`
- Change log: `reports\cleaning_changelog.csv`
- Rejected rows: `data\rejected\rejected_rows.csv`
- Match review copy: `reports\title_match_review.csv`
