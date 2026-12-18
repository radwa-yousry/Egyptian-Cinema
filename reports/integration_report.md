# Integration Report — Egyptian Cinema Dataset (Project 11)

Generated at (UTC): `2026-12-18T22:59:58Z`

## Summary of Merges

| Merge | Keys | Expected Cardinality | Actual Cardinality | Left Before | Right Before | Matched (Both) | Left Only | Right Only | Total After | Left Match % |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Main Merge: Wikipedia Films <-> Wikidata Films | `film_id` | many-to-one | one-to-one | 39 | 3,139 | 27 | 12 | 3,112 | 3,151 | 69.23% |
| Secondary Merge: Integrated Films <-> Wikimedia Pageviews | `article_title` | one-to-one / many-to-one | many-to-one | 3,151 | 0 | 0 | 3,151 | 0 | 3,151 | 0.00% |

## Merge Details & Cardinality Notes

### Main Merge: Wikipedia Films <-> Wikidata Films
- **Keys:** `film_id`
- **Cardinality:** expected `many-to-one`, observed `one-to-one`
- **Row counts:** left=39, right=3,139 -> both=27, left_only=12, right_only=3,112, total_after=3,151
- **Notes:** Merged via Role 4 accepted title_match_review links on film_id.

### Secondary Merge: Integrated Films <-> Wikimedia Pageviews
- **Keys:** `article_title`
- **Cardinality:** expected `one-to-one / many-to-one`, observed `many-to-one`
- **Row counts:** left=3,151, right=0 -> both=0, left_only=3,151, right_only=0, total_after=3,151
- **Notes:** Left join preserving all films; unmatched films carry explicit pageview_status reasons.

## Pageviews Coverage Breakdown

| Pageview Status | Film Count |
| :--- | ---: |
| `no_wikipedia_article` | 3,133 |
| `not_fetched` | 18 |
