# Egyptian Cinema  (Project 11)



## 1. Question

How has Egyptian film production evolved across decades, directors, and genres, and how does historical output compare with present-day public interest measured by English Wikipedia page views?  
This pipeline integrates Wikipedia film lists, a Wikidata SPARQL export, and the Wikimedia Pageviews API into a validated, reproducible dataset of Egyptian films, film–person links, title match reviews, and page-view records.

---

## 2. Sources

Full source-quality ratings (reliability, readability, cleanliness, longevity) are documented in [`reports/source_evaluation.md`](reports/source_evaluation.md).

1. **Wikipedia lists of Egyptian films by year (scraped HTML, 1990–1999)**  
   - **URL:** `https://en.wikipedia.org/wiki/List_of_Egyptian_films_of_{year}`  
   - **Contains:** Arabic/transliterated and English film titles, linked Wikipedia article titles, directors, cast lists, and genres.  
   - **Main defects:** Merged cells (`rowspan`/`colspan`), cast and director names packed into single cells with inconsistent Arabic/English separators, varying genre spellings, and missing article links (21 of 39 rows).
2. **Wikidata SPARQL export (CSV snapshot)**  
   - **URL:** `https://query.wikidata.org/sparql` (query saved in `data/raw/wikidata_query.sparql`, snapshot `data/raw/wikidata_films_2026-12-08.csv`).  
   - **Contains:** Wikidata film Q-IDs, titles (`filmLabel`), release dates, genres, and directors across all decades (1923–2026).  
   - **Main defects:** Multi-row fan-out (3,840 rows for 3,139 unique films — up to 100 rows for one film), mixed date precision (40.24% year-only `YYYY-01-01T00:00:00Z`), missing genres (56.41% of raw rows) and directors (19.32%), and 27 films whose title is only a Q-ID.
3. **Wikimedia Pageviews REST API (JSON)**  
   - **URL:** `https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/`  
   - **Contains:** Monthly English Wikipedia page-view counts per article (`2015-07` to `2026-11`, UTC).  
   - **Main defects:** Requires a descriptive identifying `User-Agent` header; articles may be missing (`404`), renamed/redirected, or absent when a film has no Wikipedia article.

---

## 3. How to Run

### Installation

```bash
Python 3.12 is required.

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### API Keys

No API keys are required. All three sources are public; the Wikimedia Pageviews API and Wikipedia scraper require only the descriptive `user_agent` configured in `config.yaml`.

### One-Command Offline Run (Default)

Verifies `data/raw/MANIFEST.csv` SHA-256 hashes, runs all available offline stages from saved snapshots, publishes `data/final/`, and executes all 13 validation checks:

```bash
python -m src.pipeline
```

### Useful Options (Defense & Refresh)

- **Re-run a single stage from saved data:**  
  `python -m src.pipeline --stage validation`  
  (Available stages: `manifest`, `files`, `scraping`, `cleaning`, `integration`, `transform`, `publish`, `validation`.)
- **Live download demo on a 10-record sample:**  
  `python -m src.pipeline --stage integration --fetch --sample 10`

### Dashboard

With Python 3.12, double-click `landing/index.html` for the project landing page, or open `dashboard/index.html` for the six-page interactive dashboard. Both work offline from `file://`; no server, framework, CDN or build step is required.

To regenerate the dashboard's local data payloads after the final CSVs change, run this from the repository root:

```bash
python dashboard/data/build_dashboard_data.py
```

The script reads `data/final/*.csv` and rewrites `dashboard/data/dashboard_data.json` and `dashboard/data/dashboard_data.js`. The final CSVs remain the single source of truth.

---

## 4. Row Counts & Reconciliation

| Source / Table | Raw Rows | Interim / Unique | Rejected Rows | Final Published Rows | Reconciliation Note |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Wikidata CSV** (`wikidata_films_2026-12-08.csv`) | 3,840 | 3,139 unique films | 0 invalid dates (`data/rejected/invalid_dates.csv`) | **3,139** (`data/final/films.csv`) | 3,840 raw rows collapse to 3,139 unique `film_id`s (no films dropped; 299 films have unknown release year and are retained). |
| **Wikipedia Lists** (1990–1999) | 39 | 39 (`data/interim/films_cleaned.csv`) | 0 (`data/rejected/rejected_rows.csv`) | **39** (`data/final/title_match_review.csv`) | `39 cleaned + 0 rejected = 39` input rows; 33 accepted (84.62%), 0 review (0.00%), 6 unmatched (15.38%). |
| **Film–Person Link Table** | — | 2,492 directors + 70 matched cast | 0 | **2,562** (`data/final/film_person.csv`) | Tidy long table (`director` from Wikidata + `cast` from matched Wikipedia rows). |
| **Wikimedia Pageviews** | 16 articles in 1782 month rows | 1782 monthly `ok` rows + 17 missing status rows | 0 | **1,799** (`data/final/page_views.csv`) | 16 films have at least one page-view month; 17 rows explicitly report `missing_article_title`. The last populated month is `2026-11`. |

All reconciliation checks are verified automatically in [`reports/validation_report.md`](reports/validation_report.md) (13/13 passing).

---

## 5. Key Cleaning Decisions

1. **Collapse Wikidata fan-out on `film_id` before film-level analysis:** Raw Wikidata exports repeat rows for every genre/director/date combination (3,840 rows for 3,139 films). Reshaping into tidy tables (`films.csv`, `film_genre.csv`, `film_director.csv`) prevents multi-genre films from being double-counted per decade.
2. **Retain missing metadata without imputation:** Missing directors, genres, cast, article titles, and release years are preserved as `NA` rather than invented; rows without a year are excluded only from year/decade aggregations.
3. **Explicit UTC date parsing with inferred precision:** Wikidata timestamps are parsed with `%Y-%m-%dT%H:%M:%SZ` in UTC; dates falling on `01-01` are tagged `date_precision = "year"`, full dates as `"day"`, and missing dates as `"unknown"`. When a film has multiple dates, the earliest release year (preferring `"day"` over `"year"`) is kept.
4. **Year-blocked fuzzy title matching with strict auto-accept thresholds:** Scraped Wikipedia titles are matched only against Wikidata films from the same `release_year`. Automatic acceptance requires `best_score >= 90`, `score_margin >= 15` over the runner-up, and no duplicate `film_id` collisions; scores in `[75, 90)` go to manual review (`title_match_review.csv`).
5. **Conservative deduplication on source row ID only:** Only exact repeated `row_uid` values are dropped automatically; similar titles in the same year are kept so distinct films are never silently deleted.
6. **Arabic normalization and safe cast splitting:** Diacritics, tatweel, and Alef/Teh-Marbuta/Yeh variants are normalized for matching; cast cells split on commas and spaced `و`, while unspaced `و` (e.g., `ومحمد`) is flagged as ambiguous rather than blindly split.
7. **Explicit page-view status reasons:** Every matched film without fetched page views carries a structured `pageview_status` reason (`missing_article_title`) instead of a silent null.

---

## 6. Figures

All pipeline-generated figures are saved in `reports/figures/` with full notes in [`reports/visualization_notes.md`](reports/visualization_notes.md):

1. **Films per decade** (`reports/figures/fig1_films_per_decade.png`): The 1980s have the highest Wikidata coverage (407 films out of 2,840 dated films), while the 2020s are still incomplete.
2. **Top 15 directors by number of films** (`reports/figures/fig2_top_directors.png`): Henry Barakat leads the Wikidata catalog with 81 films; films lacking a director claim are excluded from the ranking.
3. **Monthly page views for the 5 most viewed films** (`reports/figures/fig3_monthly_pageviews.png`): `Destiny (1997 film)` has the most views (122,796 total). The title, Month (UTC) axis, Views axis, and Article legend are present, and the line remains populated through 2026-11 without a false end-of-series drop to zero.
4. **Share of missing values before and after cleaning** (`reports/figures/fig4_missing_before_after.png`): `genre` is the most incomplete field (65.7% of unique films); percentages shift after collapsing duplicate raw rows without imputing missing values.
5. **Release year distribution before and after cleaning** (`reports/figures/fig5_release_year_before_after.png`): Dated records drop from 3,526 raw rows to 2,840 unique films, demonstrating how raw Wikidata rows over-count multi-genre and multi-director films.
6. **Main merge match counts** (`reports/figures/fig6_matched_vs_one_source.png` / `fig_merge_match_counts.png`): 33 of 39 scraped 1990s Wikipedia films matched Wikidata (`84.62%`), while 3,106 Wikidata-only films fall outside the 1990–1999 scraped window.

---

## 7. Limitations

- **Coverage bias:** Wikidata and English Wikipedia under-represent older or lesser-known Egyptian films; counts reflect encyclopedia coverage rather than total national film production.
- **Temporal scope mismatch:** Scraped Wikipedia lists currently cover 1990–1999 (39 rows), whereas the Wikidata snapshot spans 1923–2026 (3,139 films).
- **Pageviews proxy:** English Wikipedia page views measure English-language web curiosity rather than domestic box-office popularity.
- **Month precision:** The saved `films_dated.csv` has 86 films dated on the first day of a non-January month but no separate month-precision field, so these values remain labelled `day` and are not guessed or relabelled.
- **Missing article links:** 21 of the 39 scraped 1990–1999 film rows have no article link.
- **Incomplete metadata:** 65.7% of unique films lack a canonical genre in Wikidata, and 27 films have only a Q-number as their English label.
- **Line-ending sensitivity in ZIP downloads:** Downloading the repository as a GitHub ZIP converts CRLF to LF on text files; `src/validation.py` verifies both exact byte hashes and CRLF-normalized hashes and logs this transparently.

---

## 8. Team Roles

| Member | Role | Owned Files |
| :--- | :--- | :--- |
| **Radwa** | Files & profiling lead | `download_raw.py`, `run_files_stage.py`, `test_files_stage.py`, `test_download_raw.py`, `src/raw_snapshot.py`, `src/read_files.py`, `src/profiling.py`, `data/raw/MANIFEST.csv`, `reports/source_evaluation.md`, `reports/data_quality_report.md` |
| **Nour** | API & integration lead | `run_api_integration_stage.py`, `src/api_pageviews.py`, `src/integration.py`, `test_api_and_integration.py`, `reports/integration_report.md` |
| **Omar** | Scraping & text lead | `src/scraping.py`, `src/text_features.py`, `test_scraping.py`, `test_text_features.py` |
| **Sarah** | Cleaning lead | `src/clean.py`, `test_clean.py`, `reports/cleaning_report.md`, `reports/cleaning_changelog.csv`, `reports/missing_value_report.csv`, `data/interim/title_match_review.csv` |
| **Mahmoud** | Dates & transformation lead | `run_dates_transform_stage.py`, `src/dates.py`, `src/transform.py`, `src/figures.py`, `test_dates_transform.py`, `reports/visualization_notes.md`, `reports/figures/` |
| **Mustafa** | Validation & publishing lead | `src/validation.py`, `src/publish.py`, `src/pipeline.py`, `config.yaml`, `requirements.txt`, `data/final/*` (incl. `data_dictionary.csv`), `reports/validation_report.md`, `schedule.md`, `README.md`, `logs/pipeline.log` |
