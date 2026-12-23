#!/usr/bin/env python3
"""Build the offline dashboard payload from the repository's published CSVs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
FINAL = ROOT / "data" / "final"
OUTPUT = Path(__file__).resolve().parent


def clean(value: Any) -> Any:
    if pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def number(value: Any, integer: bool = False) -> int | float | None:
    value = clean(value)
    if value is None:
        return None
    parsed = pd.to_numeric(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return int(parsed) if integer else float(parsed)


def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [
        {str(key): clean(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def build() -> dict[str, Any]:
    films_frame = pd.read_csv(FINAL / "films.csv", dtype=str, keep_default_na=False)
    people_frame = pd.read_csv(FINAL / "film_person.csv", dtype=str, keep_default_na=False)
    views_frame = pd.read_csv(FINAL / "page_views.csv", dtype=str, keep_default_na=False)
    matches_frame = pd.read_csv(FINAL / "title_match_review.csv", dtype=str, keep_default_na=False)

    films: list[dict[str, Any]] = []
    for row in records(films_frame):
        film = dict(row)
        for field in ("release_year", "decade", "genre_count", "director_count", "total_pageviews", "pageview_months"):
            film[field] = number(film.get(field), integer=True)
        film["wiki_matched"] = str(film.get("wiki_matched") or "").lower() == "true"
        films.append(film)

    people = records(people_frame)
    for person in people:
        person["film_id"] = str(person.get("film_id") or "")
        person["person_id"] = str(person.get("person_id") or "")

    views: list[dict[str, Any]] = []
    for row in records(views_frame):
        view = dict(row)
        view["views"] = number(view.get("views"), integer=True)
        view["was_redirected"] = str(view.get("was_redirected") or "").lower() == "true"
        views.append(view)

    matches: list[dict[str, Any]] = []
    for row in records(matches_frame):
        match = dict(row)
        for field in ("release_year", "best_score", "runner_up_score", "score_margin", "candidate_count"):
            match[field] = number(match.get(field), integer=field in {"release_year", "candidate_count"})
        matches.append(match)

    film_by_id = {str(film.get("film_id")): film for film in films}
    known_years = [film["release_year"] for film in films if film.get("release_year") is not None]
    director_rows: dict[str, dict[str, Any]] = {}
    for row in people:
        if row.get("role") != "director":
            continue
        person_id = row.get("person_id")
        if not person_id:
            continue
        entry = director_rows.setdefault(
            person_id,
            {"person_id": person_id, "person_name": row.get("person_name"), "films": set(), "years": set()},
        )
        if row.get("person_name") and not entry["person_name"]:
            entry["person_name"] = row["person_name"]
        entry["films"].add(row["film_id"])
        film = film_by_id.get(row["film_id"])
        if film and film.get("release_year") is not None:
            entry["years"].add(film["release_year"])

    directors = []
    for entry in director_rows.values():
        years = entry["years"]
        directors.append({
            "person_id": entry["person_id"],
            "person_name": entry["person_name"] or "Unknown name",
            "film_count": len(entry["films"]),
            "first_year": min(years) if years else None,
            "last_year": max(years) if years else None,
        })
    directors.sort(key=lambda item: (-item["film_count"], str(item["person_name"]).casefold(), item["person_id"]))

    decade_counts: dict[int, set[str]] = {}
    precision_counts: dict[str, int] = {}
    genre_films: dict[str, set[str]] = {}
    genre_decade: dict[str, dict[int, set[str]]] = {}
    for film in films:
        film_id = str(film.get("film_id") or "")
        year = film.get("release_year")
        decade = (year // 10) * 10 if year is not None else None
        if decade is not None:
            decade_counts.setdefault(decade, set()).add(film_id)
        precision = str(film.get("date_precision") or "unknown").lower()
        precision_counts[precision] = precision_counts.get(precision, 0) + 1
        genres = sorted({part.strip() for part in str(film.get("genres") or "").split("|") if part.strip()})
        for genre in genres:
            genre_films.setdefault(genre, set()).add(film_id)
            if decade is not None:
                genre_decade.setdefault(genre, {}).setdefault(decade, set()).add(film_id)

    genre_counts = [
        {"genre": genre, "films": len(ids)}
        for genre, ids in genre_films.items()
    ]
    genre_counts.sort(key=lambda item: (-item["films"], item["genre"].casefold()))
    decade_labels = sorted(decade_counts)
    top_genres = [item["genre"] for item in genre_counts[:7]]
    genre_by_decade = [
        {
            "decade": decade,
            "genres": {
                genre: len(genre_decade.get(genre, {}).get(decade, set()))
                for genre in top_genres
            },
        }
        for decade in decade_labels
    ]

    director_decades: dict[str, dict[int, set[str]]] = {}
    for person_id in [item["person_id"] for item in directors[:6]]:
        director_decades[person_id] = {}
    for row in people:
        person_id = row.get("person_id")
        film = film_by_id.get(row["film_id"])
        if row.get("role") == "director" and person_id in director_decades and film:
            year = film.get("release_year")
            if year is not None:
                decade = (year // 10) * 10
                director_decades[person_id].setdefault(decade, set()).add(row["film_id"])
    top_directors = []
    for director in directors[:15]:
        top_directors.append({
            **director,
            "by_decade": {
                str(decade): len(ids)
                for decade, ids in sorted(director_decades.get(director["person_id"], {}).items())
            },
        })

    monthly_by_film: dict[str, dict[str, int]] = {}
    for row in views:
        if row.get("status") != "ok" or row.get("views") is None or not row.get("year_month"):
            continue
        film_id = str(row.get("film_id") or "")
        month = str(row["year_month"])
        month_rows = monthly_by_film.setdefault(film_id, {})
        month_rows[month] = month_rows.get(month, 0) + row["views"]

    pageview_films = []
    for film_id, months in monthly_by_film.items():
        film = film_by_id.get(film_id, {})
        pageview_films.append({
            "film_id": film_id,
            "title": film.get("title") or film.get("article_title") or film_id,
            "article_title": film.get("article_title"),
            "total_views": sum(months.values()),
            "month_count": len(months),
            "average_views": sum(months.values()) / len(months) if months else None,
            "months": [{"month": month, "views": months[month]} for month in sorted(months)],
        })
    pageview_films.sort(key=lambda item: (-item["total_views"], str(item["title"]).casefold()))

    missing_columns = []
    for column in films_frame.columns:
        values = films_frame[column].map(lambda value: not str(value).strip() or str(value).strip().lower() in {"nan", "none", "null"})
        missing_columns.append({
            "column": column,
            "missing": int(values.sum()),
            "percent": (float(values.mean()) * 100) if len(values) else 0.0,
        })
    missing_columns.sort(key=lambda item: (-item["percent"], item["column"]))

    match_counts = matches_frame["match_status"].value_counts().to_dict()
    view_counts = views_frame["status"].value_counts().to_dict()
    wiki_years = pd.to_numeric(matches_frame["release_year"], errors="coerce").dropna()
    matched_count = sum(film["wiki_matched"] for film in films)
    parsed_dates = pd.to_datetime(films_frame["release_date_utc"], utc=True, errors="coerce")
    ambiguous_month_precision = (
        films_frame["date_precision"].str.lower().eq("day")
        & parsed_dates.dt.day.eq(1)
        & parsed_dates.dt.month.ne(1)
    )
    ambiguous_rows = films_frame.loc[ambiguous_month_precision]
    ambiguous_example = None
    if not ambiguous_rows.empty:
        example = ambiguous_rows.iloc[0]
        ambiguous_example = {
            "title": clean(example.get("title")) or clean(example.get("film_id")) or "Untitled film",
            "date": str(clean(example.get("release_date_utc")) or "")[:10] or None,
        }
    valid_film_ids = {str(film.get("film_id")) for film in films}
    valid_people = all(
        row.get("film_id") in valid_film_ids and row.get("person_name")
        for row in people
    )
    accepted_ids = {
        str(row.get("film_id"))
        for row in matches
        if row.get("match_status") == "accepted" and row.get("film_id")
    }
    valid_view_rows = all(
        row.get("film_id") in valid_film_ids and row.get("status")
        for row in views
    )
    ok_view_rows = [row for row in views if row.get("status") == "ok"]
    valid_monthly_values = all(
        row.get("year_month") and row.get("views") is not None and row["views"] >= 0
        for row in ok_view_rows
    )
    precision_values = {"day", "year", "unknown"}
    checks = [
        {"name": "Unique film identifiers", "passed": len(valid_film_ids) == len(films) and all(valid_film_ids), "detail": f"{len(films):,} rows; identifiers are present and unique."},
        {"name": "Valid date precision labels", "passed": all(str(film.get("date_precision") or "unknown") in precision_values for film in films), "detail": "Values are limited to day, year, or unknown."},
        {"name": "Film-person references", "passed": valid_people, "detail": f"{len(people):,} links reference known films and named people."},
        {"name": "Film-person roles", "passed": all(row.get("role") in {"director", "cast"} for row in people), "detail": "Every relationship role is director or cast."},
        {"name": "Page-view references", "passed": valid_view_rows, "detail": f"{len(views):,} rows have a known film and explicit status."},
        {"name": "Page-view monthly values", "passed": valid_monthly_values, "detail": f"{len(ok_view_rows):,} ok rows have a month and non-negative numeric views."},
        {"name": "Title-match statuses", "passed": set(matches_frame["match_status"]).issubset({"accepted", "review", "unmatched"}), "detail": "Every review status is accepted, review, or unmatched."},
        {"name": "Accepted match references", "passed": accepted_ids.issubset(valid_film_ids), "detail": f"{len(accepted_ids):,} accepted matches point to published film identifiers."},
        {"name": "Match scores in range", "passed": all(
            number(value) is None or 0 <= number(value) <= 100
            for field in ("best_score", "runner_up_score", "score_margin")
            for value in matches_frame[field]
        ), "detail": "Available matching scores are within 0–100."},
        {"name": "Genre count consistency", "passed": all(
            film.get("genre_count") is None
            or film["genre_count"] == len({part.strip() for part in str(film.get("genres") or "").split("|") if part.strip()})
            for film in films
        ), "detail": "Recorded genre counts agree with the pipe-separated genre field."},
    ]

    return {
        "meta": {"title": "Egyptian Cinema Dataset"},
        "summary": {
            "films": len(films),
            "known_year": len(known_years),
            "year_min": min(known_years) if known_years else None,
            "year_max": max(known_years) if known_years else None,
            "latest_decade": (max(known_years) // 10) * 10 if known_years else None,
            "wiki_year_min": int(wiki_years.min()) if not wiki_years.empty else None,
            "wiki_year_max": int(wiki_years.max()) if not wiki_years.empty else None,
            "directors": len(directors),
            "wiki_matched": matched_count,
            "films_with_views": len(monthly_by_film),
            "films_without_genre": sum(not str(film.get("genres") or "").strip() for film in films),
            "films_without_year": len(films) - len(known_years),
            "first_day_non_january": int(ambiguous_month_precision.sum()),
            "date_precision_example": ambiguous_example,
            "wiki_rows": len(matches),
            "pageview_rows": len(views),
            "view_rows_ok": int((views_frame["status"] == "ok").sum()),
            "view_status_counts": {str(key): int(value) for key, value in view_counts.items()},
            "match_counts": {str(key): int(value) for key, value in match_counts.items()},
            "wikidata_only": sum(not film["wiki_matched"] for film in films),
            "wikipedia_only": int(match_counts.get("unmatched", 0)),
            "validation_passed": sum(check["passed"] for check in checks),
            "validation_total": len(checks),
        },
        "films": films,
        "people": people,
        "views": views,
        "matches": matches,
        "decades": [{"decade": decade, "films": len(decade_counts[decade])} for decade in decade_labels],
        "genres": genre_counts,
        "genre_by_decade": genre_by_decade,
        "precision": [{"precision": key, "films": precision_counts.get(key, 0)} for key in ("day", "year", "unknown")],
        "directors": top_directors,
        "director_leaderboard": directors,
        "pageview_films": pageview_films,
        "missing_columns": missing_columns,
        "validation_checks": checks,
    }


def main() -> None:
    data = build()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUTPUT / "dashboard_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    safe_js = serialized.replace("</", "<\\/")
    (OUTPUT / "dashboard_data.js").write_text(f"window.CINEMA_DATA={safe_js};\n", encoding="utf-8")
    print(
        "Built dashboard data: "
        f"{data['summary']['films']:,} films, "
        f"{len(data['people']):,} film-person links, "
        f"{data['summary']['pageview_rows']:,} page-view rows, "
        f"{data['summary']['validation_passed']}/{data['summary']['validation_total']} checks."
    )


if __name__ == "__main__":
    main()
