import pandas as pd
import pytest
import requests
from bs4 import BeautifulSoup

from src import scraping
from src.scraping import (
    _title_columns,
    append_manifest,
    fetch_and_parse,
    sha256_file,
    clean_cell_text,
    expand_table,
    _find_col,
    _extract_article_titles,
    _domain_allowed,
)


def _soup(html: str):
    return BeautifulSoup(html, "lxml")


def test_clean_cell_text_removes_footnotes_and_whitespace():
    soup = _soup('<td>أحمد زكي<sup class="reference">[1]</sup>   محمد</td>')
    cell = soup.find("td")
    assert clean_cell_text(cell) == "أحمد زكي محمد"


def test_expand_table_rowspan_and_colspan():
    html = """
    <table class="wikitable">
      <tr><th>Title</th><th>Director</th><th>Cast</th></tr>
      <tr><td rowspan="2">فيلم 1</td><td>مخرج 1</td><td>ممثل 1</td></tr>
      <tr><td>مخرج 2</td><td>ممثل 2</td></tr>
    </table>
    """
    table = _soup(html).find("table")
    grid = expand_table(table)
    assert grid[1] == ["فيلم 1", "مخرج 1", "ممثل 1"]
    assert grid[2] == ["فيلم 1", "مخرج 2", "ممثل 2"]


def test_expand_table_colspan():
    html = """
    <table class="wikitable">
      <tr><th colspan="2">Header</th><th>Genre</th></tr>
      <tr><td>Title</td><td>Cast</td><td>Drama</td></tr>
    </table>
    """
    table = _soup(html).find("table")
    grid = expand_table(table)
    assert grid[0] == ["Header", "Header", "Genre"]
    assert grid[1] == ["Title", "Cast", "Drama"]


def test_find_col_matches_case_insensitive():
    header = ["Arabic Title", "Director(s)", "Cast"]
    assert _find_col(header, ["title"]) == 0
    assert _find_col(header, ["director"]) == 1
    assert _find_col(header, ["genre"]) is None


def test_extract_article_titles():
    html = """
    <table class="wikitable">
      <tr><th>Title</th><th>Director</th></tr>
      <tr><td><a href="/wiki/الأرض_(فيلم)">الأرض</a></td><td>يوسف شاهين</td></tr>
      <tr><td><a href="/wiki/Category:Films">Cat</a></td><td>x</td></tr>
    </table>
    """
    table = _soup(html).find("table")
    titles = _extract_article_titles(table)
    assert titles[1] == "الأرض (فيلم)"
    assert 2 not in titles


def test_domain_allowed():
    cfg = {"allowed_domains": ["en.wikipedia.org", "query.wikidata.org"]}
    assert _domain_allowed("https://en.wikipedia.org/wiki/List_of_Egyptian_films_of_1995", cfg) is True
    assert _domain_allowed("https://example.com/page", cfg) is False

# ---------- regressions ----------

PAGE = """
<table class="wikitable">
  <tr><th>Title</th><th>Director</th><th>Cast</th><th>Genre</th></tr>
  <tr><td><a href="/wiki/The_Land">The Land</a></td><td>A</td><td>B</td><td>Drama</td></tr>
  <tr><td>No Article</td><td><a href="/wiki/Some_Director">D</a></td><td>B</td><td>Drama</td></tr>
</table>
"""


class FakeResponse:
    def __init__(self, text="", status=200):
        self.content, self.status_code = text.encode("utf-8"), status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    def fake_get(self, url, timeout=None):
        return FakeResponse("User-agent: *\nDisallow: /w/" if "robots" in url else PAGE)

    monkeypatch.setattr(requests.Session, "get", fake_get)
    monkeypatch.setattr(scraping.time, "sleep", lambda s: None)
    raw, interim = tmp_path / "raw", tmp_path / "interim"
    return {
        "user_agent": "test",
        "allowed_domains": ["en.wikipedia.org"],
        "paths": {
            "raw_folder": str(raw), "html_cache_folder": str(raw / "cache"),
            "interim_folder": str(interim), "rejected_folder": str(tmp_path / "rejected"),
            "manifest_file": str(raw / "manifest.csv"),
            "wikipedia_parsed_file": str(interim / "parsed.csv"),
        },
        "scraping": {"years": [1995, 1996], "sleep_seconds": 0, "max_retries": 2},
        "source_urls": {"wikipedia_films": "https://en.wikipedia.org/wiki/Films_{year}"},
    }


def _check_manifest(cfg, tmp_path):
    m = pd.read_csv(cfg["paths"]["manifest_file"], encoding="utf-8-sig")
    assert len(m) == 3 and m["file"].is_unique
    for _, r in m.iterrows():
        assert r["file"].startswith("cache/")
        assert sha256_file(tmp_path / "raw" / r["file"]) == r["sha256"]
    return m


def test_manifest_traces_every_download(cfg, tmp_path):
    fetch_and_parse(cfg)
    _check_manifest(cfg, tmp_path)
    fetch_and_parse({**cfg, "refresh": True})   # same-day refresh must not duplicate
    _check_manifest(cfg, tmp_path)


def test_cached_files_missing_from_manifest_are_added(cfg, tmp_path):
    fetch_and_parse(cfg)
    (tmp_path / "raw" / "manifest.csv").unlink()
    fetch_and_parse(cfg)
    _check_manifest(cfg, tmp_path)


def test_old_manifest_paths_are_repaired(cfg, tmp_path):
    fetch_and_parse(cfg)
    path = tmp_path / "raw" / "manifest.csv"
    m = pd.read_csv(path, encoding="utf-8-sig")
    m["file"] = m["file"].str.replace("cache/", "")
    m["retrieved_at_utc"] = "2026-01-01T00:00:00Z"
    m.to_csv(path, index=False, encoding="utf-8-sig")
    fetch_and_parse(cfg)
    assert set(_check_manifest(cfg, tmp_path)["retrieved_at_utc"]) == {"2026-01-01T00:00:00Z"}


def test_manifest_rows_stay_integers(tmp_path):
    path = tmp_path / "manifest.csv"
    append_manifest(path, {"file": "a.csv", "rows": 3840})
    append_manifest(path, {"file": "b.html", "rows": None})
    text = path.read_text(encoding="utf-8-sig")
    assert "3840" in text and "3840.0" not in text


def test_article_title_ignores_people_links(cfg):
    parsed, _ = fetch_and_parse(cfg)
    assert parsed["article_title"].tolist()[:2] == ["The Land", ""]


def test_article_title_keeps_colon_in_film_name():
    table = _soup('<table><tr><th>Title</th></tr><tr><td><a href="/wiki/Alexandria:_Why%3F">x</a></td></tr></table>')
    assert _extract_article_titles(table) == {1: "Alexandria: Why?"}


def test_title_columns_any_order():
    assert _title_columns(["English title", "Arabic title"]) == (1, 0)
    assert _title_columns(["English title", "Title"]) == (1, 0)
    assert _title_columns(["Title", "Director"]) == (0, None)


@pytest.mark.parametrize("status, reason", [(404, "page_not_found"), (500, "fetch_failed"), (None, "fetch_failed")])
def test_reject_reasons(cfg, monkeypatch, status, reason):
    def get(self, url, timeout=None):
        if "robots" in url:
            return FakeResponse("User-agent: *\nDisallow: /w/")
        if status is None:
            raise requests.ConnectionError("offline")
        return FakeResponse("", status)

    monkeypatch.setattr(requests.Session, "get", get)
    _, rejected = fetch_and_parse(cfg)
    assert set(rejected["reject_reason"]) == {reason}


def test_zero_retries_still_tries_once(cfg):
    cfg["scraping"]["max_retries"] = 0
    parsed, rejected = fetch_and_parse(cfg)
    assert len(parsed) == 4 and rejected.empty


def test_empty_manifest_file_is_handled(cfg, tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "manifest.csv").touch()
    fetch_and_parse(cfg)
    _check_manifest(cfg, tmp_path)


def test_write_manifest_has_no_utf8_bom(tmp_path):
    manifest = tmp_path / "MANIFEST.csv"
    scraping._write_manifest(
        pd.DataFrame([{"file": "cache/test.html", "rows": 1}]),
        manifest,
    )
    assert not manifest.read_bytes().startswith(b"\xef\xbb\xbf")
