"""Role 2: Wikimedia Pageviews API client with pagination, timeouts, retries, and offline cache.

Project 11 — Egyptian Cinema Dataset (1990s personal twist).
Integrates with Member 1's raw snapshot & manifest utilities in ``src/raw_snapshot.py``
and ``src/read_files.py``.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import requests

try:
    from src.raw_snapshot import append_manifest, hash_file
except ImportError:  # pragma: no cover - fallback when run standalone
    append_manifest = None
    hash_file = None


logger = logging.getLogger("egyptian_cinema.api_pageviews")

DEFAULT_PAGEVIEWS_BASE_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article"
)
DEFAULT_WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
DEFAULT_USER_AGENT = (
    "EgyptianCinemaCourseProject/1.0 "
    "(https://github.com/radwa-yousry/Egyptian-Cinema; student-team@example.com)"
)

PAGEVIEW_COLUMNS = [
    "film_id",
    "article_title",
    "resolved_title",
    "was_redirected",
    "year_month",
    "timestamp_utc",
    "views",
    "status",
    "retrieved_at_utc",
]


def build_identifying_headers(user_agent: str | None = None) -> dict[str, str]:
    """Return HTTP headers required by the Wikimedia REST & Action APIs.

    Wikimedia's Analytics/Pageviews API requires a descriptive ``User-Agent``
    (or ``Api-User-Agent``) containing the project name, version, and contact
    information. Requests without an identifying User-Agent risk 403/429 blocks.
    """
    ua = (user_agent or DEFAULT_USER_AGENT).strip()
    if "@" not in ua and "http" not in ua:
        ua = f"{ua} (https://github.com/radwa-yousry/Egyptian-Cinema)"
    return {
        "User-Agent": ua,
        "Accept": "application/json",
    }


def build_date_pages(
    start_yyyymmdd: str,
    end_yyyymmdd: str,
    years_per_page: int = 2,
) -> list[tuple[str, str]]:
    """Split a date range into paginated ``(start, end)`` windows in ``YYYYMMDD00`` format.

    Wikimedia Pageviews monthly endpoint expects ``YYYYMMDD00`` timestamps.
    Splitting long multi-year ranges into smaller pages prevents oversized
    responses and makes retry/resume deterministic.
    """
    start_year = int(start_yyyymmdd[:4])
    end_year = int(end_yyyymmdd[:4])
    if start_year > end_year:
        raise ValueError(f"start_year ({start_year}) > end_year ({end_year})")

    pages: list[tuple[str, str]] = []
    cur = start_year
    while cur <= end_year:
        win_end = min(cur + years_per_page - 1, end_year)
        p_start = start_yyyymmdd if cur == start_year else f"{cur}0101"
        p_end = end_yyyymmdd if win_end == end_year else f"{win_end}1231"
        pages.append((f"{p_start[:8]}00", f"{p_end[:8]}00"))
        cur = win_end + 1
    return pages


def chunk_list(items: list[Any], batch_size: int) -> list[list[Any]]:
    """Split a list into fixed-size batches for API pagination."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    return [items[i : i + batch_size] for i in range(0, len(items), batch_size)]


def fetch_with_retries(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: float = 15.0,
    max_retries: int = 5,
    backoff_factor: float = 2.0,
) -> tuple[int, dict[str, Any] | None]:
    """Execute a GET request with explicit timeout and exponential-backoff retries.

    Handles:
      - ``200 OK``: returns ``(200, parsed_json)``
      - ``404 Not Found``: returns ``(404, None)`` immediately (missing article)
      - ``429 Too Many Requests``: respects ``Retry-After`` header or backs off
      - ``500/502/503/504`` & network/timeout errors: retries up to ``max_retries``
    """
    retryable_statuses = {429, 500, 502, 503, 504}
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            resp = session.get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                return 200, resp.json()
            if resp.status_code == 404:
                logger.info("404 Not Found for %s", url)
                return 404, None
            if resp.status_code in retryable_statuses:
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    wait_s = float(retry_after)
                else:
                    wait_s = backoff_factor ** attempt
                if attempt < max_retries:
                    logger.warning(
                        "HTTP %s for %s (attempt %d/%d); retrying in %.1fs",
                        resp.status_code,
                        url,
                        attempt + 1,
                        max_retries + 1,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    continue
                logger.error(
                    "HTTP %s persisted after %d attempts for %s",
                    resp.status_code,
                    max_retries + 1,
                    url,
                )
                return resp.status_code, None

            logger.error("Non-retryable HTTP %s for %s", resp.status_code, url)
            return resp.status_code, None

        except requests.exceptions.RequestException as exc:
            last_exc = exc
            if attempt < max_retries:
                wait_s = backoff_factor ** attempt
                logger.warning(
                    "Request error for %s (%s) on attempt %d/%d; retrying in %.1fs",
                    url,
                    exc,
                    attempt + 1,
                    max_retries + 1,
                    wait_s,
                )
                time.sleep(wait_s)
            else:
                logger.error(
                    "Request failed after %d attempts for %s: %s",
                    max_retries + 1,
                    url,
                    last_exc,
                )
    return 0, None


def resolve_wikipedia_redirects(
    session: requests.Session,
    titles: list[str],
    *,
    api_url: str = DEFAULT_WIKIPEDIA_API_URL,
    batch_size: int = 50,
    timeout: float = 15.0,
    max_retries: int = 5,
    backoff_factor: float = 2.0,
    rate_limit_seconds: float = 0.25,
) -> dict[str, dict[str, Any]]:
    """Resolve Wikipedia redirects and detect missing articles in batches of 50.

    Returns a mapping ``original_title -> {"resolved_title": str, "was_redirected": bool, "exists": bool}``.
    """
    unique_titles = list(dict.fromkeys(t.strip() for t in titles if t and str(t).strip()))
    resolution: dict[str, dict[str, Any]] = {}

    batches = chunk_list(unique_titles, batch_size)
    for idx, batch in enumerate(batches, start=1):
        params = {
            "action": "query",
            "titles": "|".join(batch),
            "redirects": 1,
            "format": "json",
            "formatversion": 2,
        }
        status, payload = fetch_with_retries(
            session,
            api_url,
            params=params,
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )
        if status != 200 or not payload or "query" not in payload:
            for t in batch:
                resolution[t] = {
                    "resolved_title": t,
                    "was_redirected": False,
                    "exists": True,  # assume exists so pageviews endpoint is still attempted
                }
            continue

        q = payload["query"]
        norm_map = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir_map = {r["from"]: r["to"] for r in q.get("redirects", [])}
        missing_titles = {
            p["title"] for p in q.get("pages", []) if p.get("missing", False)
        }

        for orig in batch:
            after_norm = norm_map.get(orig, orig)
            final_title = redir_map.get(after_norm, after_norm)
            was_redirected = final_title != after_norm
            resolution[orig] = {
                "resolved_title": final_title,
                "was_redirected": was_redirected,
                "exists": final_title not in missing_titles,
            }

        logger.info("Redirect resolution batch %d/%d complete (%d titles)", idx, len(batches), len(batch))
        if idx < len(batches) and rate_limit_seconds > 0:
            time.sleep(rate_limit_seconds)

    return resolution


def _encode_article_title(title: str) -> str:
    """Convert spaces to underscores and URL-encode for Wikimedia REST API."""
    underscored = title.strip().replace(" ", "_")
    return quote(underscored, safe="")


def _sha256_fallback(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _register_manifest(
    manifest_path: Path,
    file_path: Path,
    source_url: str,
    retrieved_at_utc: str,
    rows: int,
    notes: str,
) -> None:
    """Append raw snapshot metadata to MANIFEST.csv using Member 1's helper when available."""
    sha = hash_file(file_path) if hash_file else _sha256_fallback(file_path)
    if append_manifest is not None:
        append_manifest(
            manifest_path=manifest_path,
            file_name=file_path.name,
            source_url=source_url,
            retrieved_at_utc=retrieved_at_utc,
            sha256=sha,
            rows=rows,
            notes=notes,
        )
    else:
        import csv

        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not manifest_path.exists()
        with manifest_path.open("a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(["file", "source_url", "retrieved_at_utc", "sha256", "rows", "notes"])
            writer.writerow([file_path.name, source_url, retrieved_at_utc, sha, rows, notes])


def fetch_pageviews_for_articles(
    articles_df: pd.DataFrame,
    config: dict[str, Any],
    *,
    title_col: str = "article_title",
    film_id_col: str = "film_id",
    session: requests.Session | None = None,
) -> Path:
    """Fetch monthly Wikimedia page views for all unique articles and save raw JSON snapshot.

    Uses date-window pagination, explicit timeouts, exponential-backoff retries,
    polite rate limiting, and redirect resolution. Saves raw output to
    ``data/raw/pageviews_<YYYY-MM-DD>.json`` and logs it in ``MANIFEST.csv``.
    """
    paths_cfg = config.get("paths", {})
    api_cfg = config.get("pageviews_api", {})
    urls_cfg = config.get("source_urls", {})

    raw_folder = Path(paths_cfg.get("raw_folder", "data/raw"))
    manifest_path = Path(paths_cfg.get("manifest_file", raw_folder / "MANIFEST.csv"))
    raw_folder.mkdir(parents=True, exist_ok=True)

    base_url = urls_cfg.get("pageviews_api", DEFAULT_PAGEVIEWS_BASE_URL).rstrip("/")
    project = api_cfg.get("project", "en.wikipedia")
    access = api_cfg.get("access", "all-access")
    agent = api_cfg.get("agent", "all-agents")
    granularity = api_cfg.get("granularity", "monthly")
    start_date = str(api_cfg.get("start_date", "20150701"))
    end_date = str(api_cfg.get("end_date", "20261201"))
    years_per_page = int(api_cfg.get("years_per_page", 4))
    timeout = float(api_cfg.get("timeout_seconds", 15.0))
    max_retries = int(api_cfg.get("max_retries", 5))
    backoff_factor = float(api_cfg.get("backoff_factor", 2.0))
    rate_limit = float(api_cfg.get("rate_limit_seconds", 0.2))
    user_agent = config.get("user_agent", DEFAULT_USER_AGENT)

    sess = session or requests.Session()
    sess.headers.update(build_identifying_headers(user_agent))

    work_df = articles_df[[film_id_col, title_col]].dropna(subset=[title_col]).drop_duplicates(subset=[title_col])
    titles = work_df[title_col].astype(str).tolist()

    logger.info("Resolving Wikipedia redirects for %d unique article titles...", len(titles))
    redirect_info = resolve_wikipedia_redirects(
        sess,
        titles,
        timeout=timeout,
        max_retries=max_retries,
        backoff_factor=backoff_factor,
        rate_limit_seconds=rate_limit,
    )

    date_pages = build_date_pages(start_date, end_date, years_per_page=years_per_page)
    retrieved_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    raw_records: list[dict[str, Any]] = []
    for row_idx, row in enumerate(work_df.itertuples(index=False), start=1):
        film_id = getattr(row, film_id_col)
        orig_title = str(getattr(row, title_col))
        r_info = redirect_info.get(
            orig_title,
            {"resolved_title": orig_title, "was_redirected": False, "exists": True},
        )
        resolved_title = r_info["resolved_title"]
        was_redirected = bool(r_info["was_redirected"])

        if not r_info["exists"]:
            raw_records.append(
                {
                    "film_id": film_id,
                    "article_title": orig_title,
                    "resolved_title": resolved_title,
                    "was_redirected": was_redirected,
                    "status": "missing_article",
                    "retrieved_at_utc": retrieved_at_utc,
                    "items": [],
                }
            )
            continue

        encoded = _encode_article_title(resolved_title)
        all_items: list[dict[str, Any]] = []
        final_status = "ok"

        for page_num, (p_start, p_end) in enumerate(date_pages, start=1):
            url = (
                f"{base_url}/{project}/{access}/{agent}/"
                f"{encoded}/{granularity}/{p_start}/{p_end}"
            )
            http_status, payload = fetch_with_retries(
                sess,
                url,
                timeout=timeout,
                max_retries=max_retries,
                backoff_factor=backoff_factor,
            )
            if http_status == 200 and payload:
                all_items.extend(payload.get("items", []))
                final_status = "ok"
            elif http_status == 404:
                if not all_items:
                    final_status = "missing_article"
            else:
                final_status = f"http_error_{http_status}"

            if rate_limit > 0:
                time.sleep(rate_limit)

            logger.debug(
                "Fetched page %d/%d for %s -> status=%s items=%d",
                page_num,
                len(date_pages),
                resolved_title,
                http_status,
                len(all_items),
            )

        if final_status == "ok" and not all_items:
            final_status = "no_views_recorded"

        raw_records.append(
            {
                "film_id": film_id,
                "article_title": orig_title,
                "resolved_title": resolved_title,
                "was_redirected": was_redirected,
                "status": final_status,
                "retrieved_at_utc": retrieved_at_utc,
                "items": all_items,
            }
        )
        if row_idx % 25 == 0 or row_idx == len(work_df):
            logger.info("Pageviews progress: %d/%d articles fetched", row_idx, len(work_df))

    date_tag = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_path = raw_folder / f"pageviews_{date_tag}.json"
    counter = 1
    while out_path.exists():
        out_path = raw_folder / f"pageviews_{date_tag}_{counter}.json"
        counter += 1

    envelope = {
        "source": "wikimedia_pageviews_api",
        "retrieved_at_utc": retrieved_at_utc,
        "granularity": granularity,
        "date_pages": date_pages,
        "article_count": len(raw_records),
        "records": raw_records,
    }
    out_path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")

    _register_manifest(
        manifest_path=manifest_path,
        file_path=out_path,
        source_url=base_url,
        retrieved_at_utc=retrieved_at_utc,
        rows=len(raw_records),
        notes=(
            f"Wikimedia monthly pageviews ({start_date}-{end_date}, "
            f"{len(date_pages)} date pages, {len(raw_records)} articles)"
        ),
    )
    logger.info("Saved raw pageviews snapshot to %s (%d articles)", out_path, len(raw_records))
    return out_path


def parse_pageviews_raw(
    raw_folder: Path | str,
    output_csv: Path | str | None = None,
) -> pd.DataFrame:
    """Offline parser: read all ``pageviews*.json`` raw snapshots into a tidy DataFrame.

    Never makes network requests. Produces one row per ``(film_id, year_month)``
    for articles with data, plus one sentinel row (``year_month=None``,
    ``views=pd.NA``) for missing/error articles so validation can verify every
    matched film has a page-view record or an explicit reason.
    """
    raw_dir = Path(raw_folder)
    json_files = sorted(raw_dir.glob("pageviews*.json"))
    if not json_files:
        logger.warning("No pageviews*.json files found in %s", raw_dir)
        empty_df = pd.DataFrame(columns=PAGEVIEW_COLUMNS)
        if output_csv:
            Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
            empty_df.to_csv(output_csv, index=False)
        return empty_df

    rows: list[dict[str, Any]] = []
    for jf in json_files:
        data = json.loads(jf.read_text(encoding="utf-8"))
        records = data.get("records", data if isinstance(data, list) else [])
        for rec in records:
            film_id = rec.get("film_id")
            article_title = rec.get("article_title")
            resolved_title = rec.get("resolved_title", article_title)
            was_redirected = bool(rec.get("was_redirected", False))
            status = rec.get("status", "ok")
            retrieved_at = rec.get("retrieved_at_utc")
            items = rec.get("items", [])
            retrieval_month = (
                str(retrieved_at)[:7]
                if retrieved_at and len(str(retrieved_at)) >= 7
                else None
            )

            if not items:
                rows.append(
                    {
                        "film_id": film_id,
                        "article_title": article_title,
                        "resolved_title": resolved_title,
                        "was_redirected": was_redirected,
                        "year_month": pd.NA,
                        "timestamp_utc": pd.NA,
                        "views": pd.NA,
                        "status": status,
                        "retrieved_at_utc": retrieved_at,
                    }
                )
            else:
                for item in items:
                    ts = str(item.get("timestamp", ""))
                    ym = f"{ts[:4]}-{ts[4:6]}" if len(ts) >= 6 else pd.NA
                    if retrieval_month and ym is not pd.NA and str(ym) >= retrieval_month:
                        continue
                    item_status = "ok" if status == "missing_article" else status
                    rows.append(
                        {
                            "film_id": film_id,
                            "article_title": article_title,
                            "resolved_title": resolved_title,
                            "was_redirected": was_redirected,
                            "year_month": ym,
                            "timestamp_utc": ts,
                            "views": item.get("views", pd.NA),
                            "status": item_status,
                            "retrieved_at_utc": retrieved_at,
                        }
                    )

    df = pd.DataFrame(rows, columns=PAGEVIEW_COLUMNS)
    if not df.empty:
        df["views"] = pd.to_numeric(df["views"], errors="coerce").astype("Int64")
        df = df.drop_duplicates(subset=["film_id", "article_title", "year_month"], keep="last")

    if output_csv:
        out_p = Path(output_csv)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_p, index=False, encoding="utf-8")
        logger.info("Wrote parsed page views table to %s (%d rows)", out_p, len(df))

    return df
