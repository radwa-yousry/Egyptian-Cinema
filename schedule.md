# Pipeline Schedule & Retry Plan

This document specifies how the **Project 11 — Egyptian Cinema Dataset** pipeline is scheduled for recurring refreshes and how transient failures are handled.

---

## 1. Cadence & Rationale

| Job | Frequency | Schedule (UTC) | Command | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **Monthly Full Refresh** | Monthly (3rd of each month) | `03:00 UTC` | `python -m src.pipeline --fetch` | Wikimedia Pageviews monthly aggregates finalize after month-end; running on the 3rd avoids incomplete final-month counts. |
| **Weekly Offline Verification** | Weekly (Sunday) | `02:00 UTC` | `python -m src.pipeline` | Re-verifies `data/raw/MANIFEST.csv` SHA-256 hashes, rebuilds `data/final/`, and re-runs all 10 validation checks offline. |

---

## 2. Linux / macOS (`cron`) Configuration

Edit the crontab with `crontab -e` (assuming UTC system clock or `CRON_TZ=UTC`):

```cron
CRON_TZ=UTC
PROJECT_DIR=/path/to/Egyptian-Cinema-main
PYTHON_BIN=/path/to/Egyptian-Cinema-main/.venv/bin/python

# Weekly offline integrity + validation run (Sundays at 02:00 UTC)
0 2 * * 0 cd "$PROJECT_DIR" && "$PYTHON_BIN" -m src.pipeline >> logs/cron.log 2>&1

# Monthly live API refresh + full rebuild (3rd of every month at 03:00 UTC)
0 3 3 * * cd "$PROJECT_DIR" && "$PYTHON_BIN" -m src.pipeline --fetch >> logs/cron.log 2>&1
```

---

## 3. Windows Task Scheduler Plan

Create two scheduled tasks via PowerShell (`Register-ScheduledTask`) or Task Scheduler GUI:

1. **Task Name:** `EgyptianCinema_WeeklyOfflineValidation`
   - **Trigger:** Weekly, Sunday at `02:00` (UTC).
   - **Action:** Start a program:
     - Program/script: `D:\desktop\Egyptian-Cinema-main\Egyptian-Cinema-main\.venv\Scripts\python.exe`
     - Arguments: `-m src.pipeline`
     - Start in: `D:\desktop\Egyptian-Cinema-main\Egyptian-Cinema-main`
   - **Settings:** Allow task to run on demand; stop if running longer than 1 hour; if task fails, restart every **15 minutes** up to **3 times**.

2. **Task Name:** `EgyptianCinema_MonthlyLiveRefresh`
   - **Trigger:** Monthly, Day `3` at `03:00` (UTC).
   - **Action:** Start a program:
     - Program/script: `D:\desktop\Egyptian-Cinema-main\Egyptian-Cinema-main\.venv\Scripts\python.exe`
     - Arguments: `-m src.pipeline --fetch`
     - Start in: `D:\desktop\Egyptian-Cinema-main\Egyptian-Cinema-main`
   - **Settings:** Restart on failure every **30 minutes** up to **3 times**.

---

## 4. Retry, Failure & Alerting Plan

### Built-in Code Retries (Transient Network / Rate-Limit Errors)
- **Wikipedia Scraper (`src/scraping.py`):** Respects `robots.txt`, sleeps `1.0s` between requests, enforces `timeout_seconds: 30`, and retries up to `3` times with exponential backoff (`2**attempt` seconds).
- **Wikimedia Pageviews API (`src/api_pageviews.py`):** Enforces `timeout_seconds: 15.0`, retries up to `5` times on HTTP `429/500/502/503/504` and network errors with `backoff_factor: 2.0`, and respects the `Retry-After` header.
- **Wikidata SPARQL (`download_raw.py`):** Enforces `1.0s` minimum request interval, `180s` timeout, and caches the dated CSV snapshot so subsequent runs never re-query the endpoint.

### Pipeline-Level Failure Handling
1. **Hash mismatch (fail-fast):** If `stage_manifest` detects genuine file corruption or missing raw files, the pipeline exits immediately with code `1` and logs an `ERROR` entry in `logs/pipeline.log`.
2. **Validation failure (exit code `1`):** If any of the 10 checks in `src/validation.py` fails, `reports/validation_report.md` records the failing check name and `failing_rows`, and `src/pipeline.py` exits with non-zero status so cron/Task Scheduler triggers its retry policy.
3. **Safe rollback / no silent overwrites:** Raw files in `data/raw/` are never modified or overwritten (dated filenames + SHA-256 manifest). If a live `--fetch` run fails mid-way, the previous verified raw snapshots remain intact and the pipeline can always be re-run offline via `python -m src.pipeline`.
4. **Monitoring:** Inspect `logs/pipeline.log` (all timestamps in UTC) and `reports/validation_report.md` after each scheduled run.
