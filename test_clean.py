"""Unit tests for Role 4 (src/clean.py) — cleaning, matching, and persistent manual review."""

from __future__ import annotations

import pandas as pd

from src.clean import (
    apply_manual_decisions,
    build_missing_report,
    create_title_matches,
    normalize_title,
    prepare_wikipedia,
    title_variants,
)


def test_normalize_title_and_variants() -> None:
    assert normalize_title(None) == ""
    assert normalize_title("Lu’bat Al–Ashrar [1]") == "lu'bat al-ashrar"

    variants = title_variants("El Horoub (The Escape)", "The Escape (1991 film)")
    assert "el horoub the escape" in variants
    assert "the escape" in variants
    assert "el horoub" in variants
    assert "1991 film" in variants
    assert len(variants) == len(set(variants))


def test_prepare_wikipedia_reconciles_and_dedups_by_row_uid_only() -> None:
    df = pd.DataFrame(
        [
            {"row_uid": "w1", "source_year": 1991, "title_ar_raw": "Al-Kit Kat", "article_title": "Al-Kit Kat"},
            {"row_uid": "w1", "source_year": 1991, "title_ar_raw": "Al-Kit Kat", "article_title": "Al-Kit Kat"},
            {"row_uid": "w2", "source_year": 1991, "title_ar_raw": "Al-Kit Kat 2", "article_title": None},
            {"row_uid": "", "source_year": 1991, "title_ar_raw": "No ID"},
            {"row_uid": "w3", "source_year": 1991, "title_ar_raw": ""},
        ]
    )
    changes: list[dict] = []
    cleaned, rejected = prepare_wikipedia(df, changes)

    assert len(cleaned) == 2
    assert len(rejected) == 3
    assert len(cleaned) + len(rejected) == len(df)
    assert set(rejected["reject_reason"]) == {
        "duplicate_source_row_uid",
        "missing_row_uid",
        "missing_title",
    }
    assert all(bool(c["before_after_example"]) for c in changes)


def test_create_title_matches_thresholds_and_collision_downgrade() -> None:
    wiki = pd.DataFrame(
        [
            {"row_uid": "w_exact", "source_year": 1992, "title_ar_raw": "The Kit Kat", "article_title": "The Kit Kat"},
            {"row_uid": "w_review", "source_year": 1992, "title_ar_raw": "Terrorism and Kebab", "article_title": ""},
            {"row_uid": "w_unmatched", "source_year": 1992, "title_ar_raw": "Completely Different", "article_title": ""},
            {"row_uid": "w_dup_1", "source_year": 1995, "title_ar_raw": "Shared Title", "article_title": ""},
            {"row_uid": "w_dup_2", "source_year": 1995, "title_ar_raw": "Shared Title", "article_title": ""},
        ]
    )
    wikidata = pd.DataFrame(
        [
            {"film_id": "Q1", "wikidata_title": "The Kit Kat", "release_year": 1992, "directors_list": "Dir A", "genres_list": "drama"},
            {"film_id": "Q2", "wikidata_title": "Terrorism and Barbeque", "release_year": 1992, "directors_list": "Dir B", "genres_list": "comedy"},
            {"film_id": "Q3", "wikidata_title": "Shared Title", "release_year": 1995, "directors_list": "Dir C", "genres_list": "drama"},
        ]
    )

    review = create_title_matches(wiki, wikidata).set_index("wiki_row_id")

    assert review.loc["w_exact", "match_status"] == "accepted"
    assert review.loc["w_exact", "film_id"] == "Q1"
    assert review.loc["w_review", "match_status"] == "review"
    assert review.loc["w_review", "film_id"] == ""
    assert review.loc["w_unmatched", "match_status"] == "unmatched"
    assert review.loc["w_dup_1", "match_status"] == "review"
    assert review.loc["w_dup_2", "match_status"] == "review"
    assert review.loc["w_dup_1", "film_id"] == ""


def test_apply_manual_decisions_persists_across_reruns(tmp_path) -> None:
    wiki = pd.DataFrame(
        [
            {"row_uid": "wiki_1992_0_1", "source_year": 1992, "title_ar_raw": "Terrorism and Kebab", "article_title": ""},
            {"row_uid": "wiki_1992_0_2", "source_year": 1992, "title_ar_raw": "Some Uncertain Film", "article_title": ""},
        ]
    )
    wikidata = pd.DataFrame(
        [
            {"film_id": "Q2903547", "wikidata_title": "Terrorism and Barbeque", "release_year": 1992, "directors_list": "Sherif Arafa", "genres_list": "comedy"},
            {"film_id": "Q9999999", "wikidata_title": "Some Unrelated Film", "release_year": 1992, "directors_list": "Other", "genres_list": ""},
        ]
    )

    decisions_path = tmp_path / "title_match_manual_decisions.csv"
    pd.DataFrame(
        [
            {
                "wiki_row_id": "wiki_1992_0_1",
                "approved_film_id": "Q2903547",
                "decision": "accepted",
                "reviewer": "Sarah",
                "reviewed_at_utc": "2026-12-23T00:00:00Z",
                "notes": "Same director and year",
            },
            {
                "wiki_row_id": "wiki_1992_0_2",
                "approved_film_id": "",
                "decision": "rejected",
                "reviewer": "Sarah",
                "reviewed_at_utc": "2026-12-23T00:00:00Z",
                "notes": "Different film",
            },
        ]
    ).to_csv(decisions_path, index=False, encoding="utf-8-sig")

    # Simulate re-running create_title_matches from scratch and overlaying manual decisions
    fresh_review = create_title_matches(wiki, wikidata)
    assert fresh_review.loc[fresh_review["wiki_row_id"] == "wiki_1992_0_1", "match_status"].iloc[0] == "review"

    final_review = apply_manual_decisions(fresh_review, decisions_path).set_index("wiki_row_id")
    assert final_review.loc["wiki_1992_0_1", "match_status"] == "accepted"
    assert final_review.loc["wiki_1992_0_1", "film_id"] == "Q2903547"
    assert "Manual review accepted" in str(final_review.loc["wiki_1992_0_1", "decision_reason"])
    assert final_review.loc["wiki_1992_0_2", "match_status"] == "unmatched"
    assert final_review.loc["wiki_1992_0_2", "film_id"] == ""


def test_build_missing_report() -> None:
    df = pd.DataFrame({"a": [1, None], "b": ["x", "y"]})
    report = build_missing_report(df).set_index("column")
    assert report.loc["a", "missing_rows"] == 1
    assert report.loc["a", "missing_percentage"] == 50.0
    assert report.loc["b", "missing_rows"] == 0
