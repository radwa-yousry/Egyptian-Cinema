"""Reuse or fetch the single Wikidata CSV for the Egyptian cinema files stage."""

import csv
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import yaml

from src.raw_snapshot import (
    MANIFEST_COLUMNS,
    add_to_manifest,
    count_rows,
    get_utc_timestamp,
    hash_file,
    normalize_manifest_line_endings,
    setup_logging,
    verify_manifest,
)


PROJECT_ROOT = Path(__file__).resolve().parent
REQUEST_DELAY_SECONDS = 1.0
REQUEST_TIMEOUT_SECONDS = 180
MAX_ATTEMPTS = 4
RETRY_STATUSES = {429, 500, 502, 503, 504}


def load_config():
    config_path = PROJECT_ROOT / "config.yaml"
    with open(config_path, "r", encoding="utf-8") as config_file:
        return yaml.safe_load(config_file)


def absolute_path(relative_path):
    return PROJECT_ROOT / relative_path


def is_allowed(url):
    """Return whether a URL's hostname is in the configured source allowlist."""
    try:
        hostname = urlsplit(url).hostname
    except ValueError:
        return False
    if hostname is None:
        return False
    allowed_domains = load_config().get("allowed_domains", [])
    return hostname.lower() in {domain.lower() for domain in allowed_domains}


def request_bytes(url, user_agent, headers=None):
    """Fetch one URL while enforcing the global minimum request interval."""
    if not is_allowed(url):
        raise RuntimeError("Scope lock rejected URL outside allowed_domains: " + url)

    previous_request = getattr(request_bytes, "last_request", None)
    if previous_request is not None:
        remaining = REQUEST_DELAY_SECONDS - (time.monotonic() - previous_request)
        if remaining > 0:
            time.sleep(remaining)

    request_headers = {"User-Agent": user_agent}
    if headers:
        request_headers.update(headers)
    request = Request(url, headers=request_headers)
    request_bytes.last_request = time.monotonic()
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return response.status, response.read(), response.headers.get("Content-Type", "")


def request_with_retries(url, user_agent, headers=None):
    """Try a request up to MAX_ATTEMPTS times, waiting 2, 4, then 8 seconds."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return request_bytes(url, user_agent, headers=headers)
        except (URLError, TimeoutError, OSError) as error:
            # A wrong query (such as HTTP 400) will not succeed on a retry.
            if isinstance(error, HTTPError) and error.code not in RETRY_STATUSES:
                raise
            if attempt == MAX_ATTEMPTS:
                raise
            wait_seconds = 2 ** attempt
            logging.warning(
                "Request attempt %s of %s failed (%s); retrying in %s seconds.",
                attempt, MAX_ATTEMPTS, error, wait_seconds,
            )
            time.sleep(wait_seconds)


def read_manifest(manifest_path):
    if not manifest_path.exists():
        return []
    with open(manifest_path, "r", encoding="utf-8", newline="") as manifest_file:
        reader = csv.DictReader(manifest_file)
        if reader.fieldnames != MANIFEST_COLUMNS:
            raise ValueError("The manifest header does not match the required columns.")
        return list(reader)


def write_manifest(manifest_path, entries):
    with open(manifest_path, "w", encoding="utf-8", newline="") as manifest_file:
        writer = csv.DictWriter(
            manifest_file,
            fieldnames=MANIFEST_COLUMNS,
            lineterminator="\r\n",
        )
        writer.writeheader()
        writer.writerows(entries)
    normalize_manifest_line_endings(manifest_path)


def register_file(
    path,
    source_url,
    notes,
    manifest_path,
    row_count=None,
    manifest_file=None,
):
    path = Path(path)
    manifest_file = manifest_file or path.relative_to(manifest_path.parent).as_posix()
    recorded_rows = count_rows(path) if row_count is None else row_count
    file_hash = hash_file(path)
    entries = read_manifest(manifest_path)
    for entry in entries:
        if entry["file"] != manifest_file:
            continue
        if (
            entry["source_url"] == source_url
            and entry["sha256"] == file_hash
            and entry["rows"] == str(recorded_rows)
            and entry["notes"] == notes
        ):
            return
        entry.update(
            {
                "source_url": source_url,
                "retrieved_at_utc": (
                    entry.get("retrieved_at_utc")
                    if entry.get("sha256") == file_hash
                    else get_utc_timestamp()
                ),
                "sha256": file_hash,
                "rows": recorded_rows,
                "notes": notes,
            }
        )
        write_manifest(manifest_path, entries)
        print("MANIFEST updated {} ({} rows)".format(path.name, recorded_rows))
        return

    add_to_manifest(
        manifest_path=manifest_path,
        file_name=manifest_file,
        source_url=source_url,
        retrieved_at_utc=get_utc_timestamp(),
        sha256=file_hash,
        rows=recorded_rows,
        notes=notes,
    )
    print("MANIFEST added {} ({} rows)".format(path.name, recorded_rows))


def query_wikidata(config, raw_folder, manifest_path):
    endpoint = config["source_urls"]["wikidata_query_service"].rstrip("/") + "/sparql"
    if not is_allowed(endpoint):
        raise RuntimeError("Scope lock rejected Wikidata URL: " + endpoint)
    query_path = raw_folder / "wikidata_query.sparql"
    user_agent = config["user_agent"]
    saved_csvs = sorted(raw_folder.glob("wikidata_films_*.csv"))
    if len(saved_csvs) > 1:
        raise RuntimeError(
            "Scope lock allows one Wikidata CSV; found {}.".format(len(saved_csvs))
        )
    if saved_csvs:
        output_path = saved_csvs[0]
        print("CACHE HIT {} (no Wikidata query)".format(output_path.name))
        if not any(row["file"] == output_path.name for row in read_manifest(manifest_path)):
            register_file(
                output_path,
                endpoint,
                "Existing Wikidata CSV from data/raw/wikidata_query.sparql.",
                manifest_path,
            )
        return output_path

    query_text = query_path.read_text(encoding="utf-8")
    url = endpoint + "?" + urlencode({"query": query_text})
    logging.info("Submitting the saved SPARQL query once to %s.", endpoint)
    try:
        status, content, _ = request_with_retries(
            url,
            user_agent,
            headers={"Accept": "text/csv"},
        )
    except (URLError, TimeoutError, OSError):
        logging.exception("Wikidata SPARQL request failed.")
        raise
    if status != 200:
        logging.error("Wikidata returned HTTP %s.", status)
        raise RuntimeError("Wikidata returned HTTP {}".format(status))
    text = content.decode("utf-8-sig")
    if not text.strip():
        logging.error("Wikidata returned an empty CSV response.")
        raise RuntimeError("Wikidata returned an empty CSV response.")
    if not text.lstrip().startswith("?") and "," not in text.splitlines()[0]:
        logging.error("Wikidata response did not look like CSV.")
        raise RuntimeError("Wikidata response did not look like CSV.")

    output_path = raw_folder / (
        "wikidata_films_{}.csv".format(datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    )
    output_path.write_text(text, encoding="utf-8", newline="")
    query_note = "Query run {} UTC via GET {} with Accept: text/csv and configured User-Agent.".format(
        get_utc_timestamp(), endpoint
    )
    register_file(output_path, endpoint, query_note, manifest_path)
    logging.info("Saved the one Wikidata CSV result to %s.", output_path)
    print(
        "WIKIDATA saved query HTTP {} ({} bytes, {} records)".format(
            status, len(content), count_rows(output_path)
        )
    )
    return output_path


def main():
    config = load_config()
    paths = config["paths"]
    raw_folder = absolute_path(paths["raw_folder"])
    manifest_path = absolute_path(paths["manifest_file"])
    raw_folder.mkdir(parents=True, exist_ok=True)
    setup_logging(absolute_path(paths["log_file"]))
    normalize_manifest_line_endings(manifest_path)

    query_path = raw_folder / "wikidata_query.sparql"
    if not query_path.exists():
        raise FileNotFoundError("Required saved query is missing: {}".format(query_path))
    query_source_url = (
        config["source_urls"]["wikidata_query_service"].rstrip("/") + "/sparql"
    )
    with open(query_path, "r", encoding="utf-8") as query_file:
        query_line_count = sum(1 for _ in query_file)
    register_file(
        query_path,
        query_source_url,
        "SPARQL query used for the Wikidata CSV",
        manifest_path,
        row_count=query_line_count,
    )
    wikidata_path = query_wikidata(config, raw_folder, manifest_path)
    csv_entry = next(
        (
            entry
            for entry in read_manifest(manifest_path)
            if entry["file"] == wikidata_path.name
        ),
        None,
    )
    if csv_entry is None:
        raise RuntimeError("Wikidata CSV was not registered in the manifest.")
    query_file_note = "SPARQL query used for the Wikidata CSV. " + csv_entry["notes"]
    register_file(
        query_path,
        query_source_url,
        query_file_note,
        manifest_path,
        row_count=query_line_count,
    )
    normalize_manifest_line_endings(manifest_path)
    print("Wikidata-only stage; manifest hash verification:")
    if not verify_manifest(manifest_path):
        raise RuntimeError("Manifest verification failed after Wikidata processing.")
    print("Wikidata CSV ready: {}".format(wikidata_path.name))


if __name__ == "__main__":
    main()
