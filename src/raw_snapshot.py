"""Save local raw files, record them in a manifest, and verify their hashes."""

import csv
import hashlib
import json
import logging
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


MANIFEST_COLUMNS = [
    "file",
    "source_url",
    "retrieved_at_utc",
    "sha256",
    "rows",
    "notes",
]


def setup_logging(log_path):
    """Write simple log messages with timestamps in UTC."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s UTC %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    formatter.converter = time.gmtime

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.addHandler(file_handler)
    return logger


def hash_file(file_path):
    """Return a file's SHA-256 hash, reading it in small chunks."""
    file_hash = hashlib.sha256()

    # Read a small piece at a time so large raw files fit in memory.
    with open(file_path, "rb") as raw_file:
        while True:
            file_chunk = raw_file.read(1024 * 1024)
            if not file_chunk:
                break
            file_hash.update(file_chunk)

    return file_hash.hexdigest()


def get_unique_snapshot_path(raw_folder, source_name, file_extension):
    """Choose a dated filename that will not overwrite an existing snapshot."""
    raw_folder = Path(raw_folder)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    safe_name = Path(source_name).stem
    if file_extension and not file_extension.startswith("."):
        file_extension = "." + file_extension

    # Keep the requested date in every filename and add a counter on collision.
    snapshot_path = raw_folder / (safe_name + "_" + today + file_extension)
    counter = 2
    while snapshot_path.exists():
        snapshot_path = raw_folder / (
            safe_name + "_" + today + "_" + str(counter).zfill(2) + file_extension
        )
        counter += 1

    return snapshot_path


def save_raw_file(source_path, source_name, raw_folder):
    """Copy a local source file into the raw folder under a dated filename."""
    source_path = Path(source_path)
    raw_folder = Path(raw_folder)
    raw_folder.mkdir(parents=True, exist_ok=True)

    # Copy the bytes unchanged so the original input remains untouched.
    snapshot_path = get_unique_snapshot_path(
        raw_folder,
        source_name,
        source_path.suffix,
    )
    shutil.copyfile(source_path, snapshot_path)
    logging.info("Saved raw snapshot: %s", snapshot_path)
    return snapshot_path


def append_manifest(
    manifest_path,
    file_name,
    source_url,
    retrieved_at_utc,
    sha256,
    rows,
    notes,
):
    """Append one snapshot record, creating the exact manifest header if needed."""
    manifest_path = Path(manifest_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    # Do not silently add rows to a manifest with a different column layout.
    if manifest_path.exists():
        with open(manifest_path, "r", encoding="utf-8", newline="") as manifest_file:
            reader = csv.reader(manifest_file)
            header = next(reader, [])
        if header != MANIFEST_COLUMNS:
            raise ValueError("The manifest header does not match the required columns.")

    # Create the header only for the first saved raw file.
    write_header = not manifest_path.exists()
    with open(manifest_path, "a", encoding="utf-8", newline="") as manifest_file:
        writer = csv.DictWriter(
            manifest_file,
            fieldnames=MANIFEST_COLUMNS,
            lineterminator="\r\n",
        )
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "file": file_name,
                "source_url": source_url,
                "retrieved_at_utc": retrieved_at_utc,
                "sha256": sha256,
                "rows": rows,
                "notes": notes,
            }
        )

    logging.info("Added %s to the manifest", file_name)


def normalize_manifest_line_endings(manifest_path):
    """Rewrite a manifest with consistent Windows CSV line endings."""
    manifest_path = Path(manifest_path)
    if not manifest_path.exists():
        return
    content = manifest_path.read_bytes()
    normalized = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    normalized = normalized.replace(b"\n", b"\r\n")
    if normalized != content:
        manifest_path.write_bytes(normalized)


def add_to_manifest(
    manifest_path,
    file_name,
    source_url,
    retrieved_at_utc,
    sha256,
    rows,
    notes,
):
    """Add one raw file's provenance and measured metadata to the manifest."""
    append_manifest(
        manifest_path=manifest_path,
        file_name=file_name,
        source_url=source_url,
        retrieved_at_utc=retrieved_at_utc,
        sha256=sha256,
        rows=rows,
        notes=notes,
    )


def get_utc_timestamp():
    """Return the current UTC time in an unambiguous ISO format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def count_rows(file_path):
    """Count CSV records, JSON items, or HTML table rows without downloading."""
    file_path = Path(file_path)
    extension = file_path.suffix.lower()

    # Count CSV data rows without treating the header as a record.
    if extension == ".csv":
        with open(file_path, "r", encoding="utf-8", newline="") as raw_file:
            row_count = sum(1 for _ in csv.reader(raw_file))
        return max(row_count - 1, 0)

    # Count the common item-list forms used by the pageviews API.
    if extension == ".json":
        with open(file_path, "r", encoding="utf-8") as raw_file:
            json_data = json.load(raw_file)
        if isinstance(json_data, list):
            return len(json_data)
        if isinstance(json_data, dict):
            if isinstance(json_data.get("items"), list):
                return len(json_data["items"])
            if isinstance(json_data.get("results"), list):
                return len(json_data["results"])
        return 1

    # Use pandas' HTML table reader to count actual saved table rows.
    if extension in [".html", ".htm"]:
        html_tables = pd.read_html(file_path, encoding="utf-8")
        row_count = 0
        for table in html_tables:
            row_count += len(table)
        return row_count

    # For other formats, count non-empty text lines as a simple fallback.
    with open(file_path, "r", encoding="utf-8") as raw_file:
        row_count = sum(1 for line in raw_file if line.strip())
    return row_count


def verify_manifest(manifest_path):
    """Recompute every stored hash and print PASS or FAIL for each file."""
    manifest_path = Path(manifest_path)
    if not manifest_path.exists():
        print("FAIL MANIFEST.csv (manifest is missing)")
        return False

    all_files_passed = True
    manifest = pd.read_csv(manifest_path, dtype=str, encoding="utf-8")
    if manifest.empty:
        print("FAIL MANIFEST.csv (manifest has no data rows)")
        return False

    # Check each entry against the file stored beside the manifest.
    for _, manifest_row in manifest.iterrows():
        file_path = manifest_path.parent / manifest_row["file"]
        if not file_path.exists():
            print("FAIL " + manifest_row["file"] + " (file is missing)")
            logging.error("Manifest file is missing: %s", file_path)
            all_files_passed = False
            continue

        calculated_hash = hash_file(file_path)
        if calculated_hash == manifest_row["sha256"]:
            print("PASS " + manifest_row["file"])
            logging.info("Hash verified: %s", file_path)
        else:
            print("FAIL " + manifest_row["file"] + " (hash mismatch)")
            logging.error("Hash mismatch: %s", file_path)
            all_files_passed = False

    return all_files_passed
