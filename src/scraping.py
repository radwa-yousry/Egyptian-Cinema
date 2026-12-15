"""
Role 3 — Ethical scraper + Wikipedia wikitables parser
Aligned to config.yaml (no personal twist).
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
import yaml
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

ROBOTS_URL = "https://en.wikipedia.org/robots.txt"
ROBOTS_GLOB = "*_robots_en_wikipedia_org.txt"
MANIFEST_COLS = ["file", "source_url", "retrieved_at_utc", "sha256", "rows", "notes"]
PARSED_COLS = [
    "row_uid", "source_year", "table_index", "row_index",
    "title_ar_raw", "title_en_raw", "article_title",
    "director_raw", "cast_raw", "genre_raw",
    "source_url", "cached_file",
]
REJECTED_COLS = ["source_year", "table_index", "row_index", "reject_reason", "raw_text"]


# ---------- helpers ----------

def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def append_manifest(manifest_path: Path, row: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    df_new = pd.DataFrame([{c: row.get(c) for c in MANIFEST_COLS}])
    if manifest_path.exists():
        df_old = pd.read_csv(manifest_path)
        df = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df = df_new
    df.to_csv(manifest_path, index=False)


def _domain_allowed(url: str, cfg: dict) -> bool:
    allowed = cfg.get("allowed_domains") or []
    host = urlparse(url).hostname or ""
    return host in allowed if allowed else True


# ---------- robots.txt ----------

def get_robots_parser(cfg: dict, session: requests.Session) -> RobotFileParser:
    cache_dir = Path(cfg["paths"]["html_cache_folder"])
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = Path(cfg["paths"]["manifest_file"])
    timeout = cfg.get("scraping", {}).get("timeout_seconds", 30)

    cached = sorted(cache_dir.glob(ROBOTS_GLOB))
    if cached and not cfg.get("refresh", False):
        robots_file = cached[-1]
        logger.info("robots_cache_hit file=%s", robots_file.name)
    else:
        resp = session.get(ROBOTS_URL, timeout=timeout)
        resp.raise_for_status()
        stamp = datetime.now(timezone.utc).date().isoformat()
        robots_file = cache_dir / f"{stamp}_robots_en_wikipedia_org.txt"
        robots_file.write_bytes(resp.content)
        logger.info("robots_fetched file=%s", robots_file.name)
        append_manifest(manifest_path, {
            "file": robots_file.name,
            "source_url": ROBOTS_URL,
            "retrieved_at_utc": utc_now(),
            "sha256": sha256_file(robots_file),
            "rows": None,
            "notes": "robots.txt snapshot for en.wikipedia.org",
        })

    rp = RobotFileParser()
    rp.parse(robots_file.read_text(encoding="utf-8", errors="ignore").splitlines())
    return rp


# ---------- HTML / table parsing ----------

def clean_cell_text(cell) -> str:
    for sup in cell.find_all("sup", class_="reference"):
        sup.decompose()
    txt = cell.get_text(" ", strip=True)
    txt = re.sub(r"\[[^\]]*\]", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def expand_table(table_tag) -> list[list[str]]:
    grid, pending = [], {}
    for tr in table_tag.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        row_cells, col = [], 0
        for cell in cells:
            while col in pending:
                rem, txt = pending[col]
                row_cells.append(txt)
                if rem - 1 > 0:
                    pending[col] = [rem - 1, txt]
                else:
                    del pending[col]
                col += 1

            txt = clean_cell_text(cell)
            try:
                rs = int(cell.get("rowspan", 1) or 1)
            except ValueError:
                rs = 1
            try:
                cs = int(cell.get("colspan", 1) or 1)
            except ValueError:
                cs = 1

            for k in range(cs):
                row_cells.append(txt)
                if rs > 1:
                    pending[col + k] = [rs - 1, txt]
                col += 1

        while col in pending:
            rem, txt = pending[col]
            row_cells.append(txt)
            if rem - 1 > 0:
                pending[col] = [rem - 1, txt]
            else:
                del pending[col]
            col += 1
        grid.append(row_cells)
    return grid


def _find_col(header, keywords):
    for i, h in enumerate(header):
        hl = h.lower()
        if any(k.lower() in hl for k in keywords):
            return i
    return None


def _extract_article_titles(table_tag) -> dict[int, str]:
    out = {}
    trs = table_tag.find_all("tr")
    for r_idx, tr in enumerate(trs[1:], start=1):
        for a in tr.find_all("a", href=True):
            m = re.search(r"/wiki/([^#?]+)", a["href"])
            if m:
                slug = unquote(m.group(1))
                if ":" not in slug:
                    out[r_idx] = slug.replace("_", " ")
                    break
    return out


def parse_wikipedia_html(html_path: Path, year: int, source_url: str):
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8", errors="ignore"), "lxml")
    parsed, rejected = [], []

    tables = soup.find_all("table", class_=re.compile("wikitable"))
    if not tables:
        rejected.append({
            "source_year": year, "table_index": -1, "row_index": -1,
            "reject_reason": "no_wikitable_found", "raw_text": html_path.name,
        })
        return parsed, rejected

    for t_idx, table in enumerate(tables):
        grid = expand_table(table)
        if not grid:
            continue

        header = grid[0]
        idx_ar = _find_col(header, ["العنوان", "arabic", "title"])
        idx_en = _find_col(header, ["english", "إنجليزي", "translit"])
        idx_dir = _find_col(header, ["director", "إخراج", "مخرج"])
        idx_cast = _find_col(header, ["cast", "starring", "بطولة", "تمثيل"])
        idx_genre = _find_col(header, ["genre", "نوع", "تصنيف"])

        if idx_dir is None and idx_cast is None:
            rejected.append({
                "source_year": year, "table_index": t_idx, "row_index": 0,
                "reject_reason": "unrecognized_table_header", "raw_text": " | ".join(header),
            })
            continue

        article_titles_by_row = _extract_article_titles(table)

        for r_idx, row in enumerate(grid[1:], start=1):
            if not any(row):
                rejected.append({
                    "source_year": year, "table_index": t_idx, "row_index": r_idx,
                    "reject_reason": "empty_row", "raw_text": "",
                })
                continue

            def cell(i):
                return row[i] if i is not None and i < len(row) else ""

            title_ar = cell(idx_ar)
            title_en = cell(idx_en)

            if not (title_ar or title_en):
                rejected.append({
                    "source_year": year, "table_index": t_idx, "row_index": r_idx,
                    "reject_reason": "no_title", "raw_text": " | ".join(row),
                })
                continue

            parsed.append({
                "row_uid": f"wiki_{year}_{t_idx}_{r_idx}",
                "source_year": year,
                "table_index": t_idx,
                "row_index": r_idx,
                "title_ar_raw": title_ar,
                "title_en_raw": title_en,
                "article_title": article_titles_by_row.get(r_idx, ""),
                "director_raw": cell(idx_dir),
                "cast_raw": cell(idx_cast),
                "genre_raw": cell(idx_genre),
                "source_url": source_url,
                "cached_file": html_path.name,
            })

    return parsed, rejected


# ---------- driver ----------

def fetch_and_parse(cfg: dict):
    ua = cfg["user_agent"]
    cache_dir = Path(cfg["paths"]["html_cache_folder"])
    interim_dir = Path(cfg["paths"]["interim_folder"])
    rejected_dir = Path(cfg["paths"]["rejected_folder"])
    manifest_path = Path(cfg["paths"]["manifest_file"])
    parsed_out = Path(cfg["paths"]["wikipedia_parsed_file"])

    for d in (cache_dir, interim_dir, rejected_dir):
        d.mkdir(parents=True, exist_ok=True)

    sc = cfg.get("scraping", {})
    sleep_seconds = sc.get("sleep_seconds", 1.0)
    timeout = sc.get("timeout_seconds", 30)
    max_retries = sc.get("max_retries", 3)

    session = requests.Session()
    session.headers.update({"User-Agent": ua})

    rp = get_robots_parser(cfg, session)

    y0, y1 = sc["years"]
    url_template = cfg["source_urls"]["wikipedia_films"]
    all_parsed, all_rejected = [], []

    for year in range(y0, y1 + 1):
        url = url_template.format(year=year)

        if not _domain_allowed(url, cfg):
            logger.warning("domain_not_allowed url=%s", url)
            all_rejected.append({
                "source_year": year, "table_index": -1, "row_index": -1,
                "reject_reason": "domain_not_allowed", "raw_text": url,
            })
            continue

        if not rp.can_fetch(ua, url):
            logger.warning("robots_disallowed year=%s url=%s", year, url)
            all_rejected.append({
                "source_year": year, "table_index": -1, "row_index": -1,
                "reject_reason": "robots_disallowed", "raw_text": url,
            })
            continue

        cached = sorted(cache_dir.glob(f"*_list_of_egyptian_films_of_{year}.html"))
        if cached and not cfg.get("refresh", False):
            html_path = cached[-1]
            logger.info("cache_hit year=%s file=%s", year, html_path.name)
        else:
            time.sleep(sleep_seconds)
            resp, last_err = None, None
            for attempt in range(max_retries):
                try:
                    resp = session.get(url, timeout=timeout)
                    if resp.status_code == 404:
                        break
                    resp.raise_for_status()
                    last_err = None
                    break
                except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as e:
                    last_err = e
                    logger.warning("fetch_retry year=%s attempt=%s err=%s", year, attempt + 1, e)
                    time.sleep(2 ** attempt)

            if resp is None or resp.status_code == 404:
                logger.warning("page_not_found year=%s url=%s", year, url)
                all_rejected.append({
                    "source_year": year, "table_index": -1, "row_index": -1,
                    "reject_reason": "page_not_found", "raw_text": url,
                })
                continue
            if last_err is not None:
                all_rejected.append({
                    "source_year": year, "table_index": -1, "row_index": -1,
                    "reject_reason": "fetch_failed", "raw_text": str(last_err),
                })
                continue

            stamp = datetime.now(timezone.utc).date().isoformat()
            html_path = cache_dir / f"{stamp}_list_of_egyptian_films_of_{year}.html"
            html_path.write_bytes(resp.content)
            logger.info("fetched_live year=%s file=%s", year, html_path.name)

            append_manifest(manifest_path, {
                "file": html_path.name,
                "source_url": url,
                "retrieved_at_utc": utc_now(),
                "sha256": sha256_file(html_path),
                "rows": None,
                "notes": f"Wikipedia list page {year}",
            })

        parsed, rejected = parse_wikipedia_html(html_path, year, url)
        all_parsed.extend(parsed)
        all_rejected.extend(rejected)

    parsed_df = pd.DataFrame(all_parsed, columns=PARSED_COLS)
    rejected_df = pd.DataFrame(all_rejected, columns=REJECTED_COLS)

    parsed_df.to_csv(parsed_out, index=False)
    rejected_df.to_csv(rejected_dir / "wikipedia_rejected.csv", index=False)
    logger.info("wrote %s rows=%s rejected=%s", parsed_out.name, len(parsed_df), len(rejected_df))
    return parsed_df, rejected_df


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s UTC %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler("logs/pipeline.log", encoding="utf-8"),
        ],
    )
    fetch_and_parse(load_config())