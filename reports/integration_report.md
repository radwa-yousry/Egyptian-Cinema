# Integration Report — Egyptian Cinema Dataset (Project 11)

Generated at (UTC): `2026-12-23T11:08:46Z`

## Summary of Merges

| Merge | Keys | Expected Cardinality | Actual Cardinality | Left Before | Right Before | Matched (Both) | Left Only | Right Only | Total After | Left Match % |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Main Merge: Wikipedia Films <-> Wikidata Films | `film_id` | many-to-one | one-to-one | 39 | 3,139 | 33 | 6 | 3,106 | 3,145 | 84.62% |
| Secondary Merge: Integrated Films <-> Wikimedia Pageviews | `article_title` | one-to-one / many-to-one | one-to-one | 3,145 | 16 | 16 | 3,129 | 0 | 3,145 | 0.51% |

## Merge Details & Cardinality Notes

### Main Merge: Wikipedia Films <-> Wikidata Films
- **Keys:** `film_id`
- **Cardinality:** expected `many-to-one`, observed `one-to-one`
- **Row counts:** left=39, right=3,139 -> both=33, left_only=6, right_only=3,106, total_after=3,145
- **Notes:** Merged via Role 4 accepted title_match_review links on film_id.

### Secondary Merge: Integrated Films <-> Wikimedia Pageviews
- **Keys:** `article_title`
- **Cardinality:** expected `one-to-one / many-to-one`, observed `one-to-one`
- **Row counts:** left=3,145, right=16 -> both=16, left_only=3,129, right_only=0, total_after=3,145
- **Notes:** Left join preserving all films; unmatched films carry explicit pageview_status reasons.

## Pageviews Coverage Breakdown

| Pageview Status | Film Count |
| :--- | ---: |
| `no_wikipedia_article` | 3,127 |
| `ok` | 12 |
| `missing_article` | 4 |
| `not_fetched` | 2 |
