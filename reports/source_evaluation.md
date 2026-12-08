# Source evaluation

This is a text-only evaluation. No Wikipedia or pageviews requests are made by the Files and profiling stage.

## Wikipedia film lists

- URL: https://en.wikipedia.org/wiki/List_of_Egyptian_films_of_{year}
- Reliability: Medium. Wikipedia is collaboratively maintained and entries may be cited, but completeness and accuracy vary by page.
- Readability: High for people; medium for code because HTML tables, footnotes, and markup can change.
- Cleanliness: Medium-low. Titles, footnotes, missing fields, and row formats need validation before analysis.
- Longevity: Pages are likely to remain available, but their contents, markup, or locations can change.

## Wikidata CSV

- URL: https://query.wikidata.org/
- Reliability: Medium. Wikidata is community-maintained; claim coverage and accuracy vary, although individual claims may have sources.
- Readability: High for software because the query result is CSV; entity identifiers and SPARQL property meanings require interpretation.
- Cleanliness: Mixed. Structured columns are convenient, but optional claims can be missing and multiple claims can produce multiple rows for one film.
- Longevity: Items and claims can be edited or merged, and endpoint behavior can change. Keeping the query and dated CSV snapshot supports reproducibility.

## Wikimedia pageviews API

- URL: https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/
- Reliability: High for the API's reported pageview counts, but low as a proxy for film popularity because it measures article visits.
- Readability: Medium-high for code because responses are structured JSON with monthly records.
- Cleanliness: Medium-high for returned records; article title matching and missing or renamed pages can cause gaps or 404 responses.
- Longevity: The versioned API, response fields, history, and metric definitions may change; articles can also be renamed or removed.
