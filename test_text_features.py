import pandas as pd
import pytest

from src.text_features import (
    GENRE_MAP,
    append_changelog,
    normalize_arabic,
    split_names,
    map_genre,
    strip_footnotes,
    extract_year_in_parens,
    has_arabic,
    is_short_film,
    is_documentary,
)


def test_normalize_alef_variants():
    assert normalize_arabic("الأرض") == normalize_arabic("الارض")
    assert normalize_arabic("إحسان") == normalize_arabic("احسان")
    assert normalize_arabic("آدم") == normalize_arabic("ادم")


def test_normalize_teh_marbuta_and_alef_maksura():
    assert normalize_arabic("مدرسة") == normalize_arabic("مدرسه")
    assert normalize_arabic("مصطفى") == normalize_arabic("مصطفي")


def test_normalize_diacritics_and_tatweel():
    assert normalize_arabic("فيلمٌ") == "فيلم"
    assert normalize_arabic("مـــدرســة") == "مدرسه"


def test_normalize_arabic_digits():
    assert normalize_arabic("فيلم ١٩٩٥") == "فيلم 1995"


def test_normalize_strips_footnotes_and_parens():
    assert normalize_arabic("الأرض [1] (فيلم)") == "الارض"


def test_normalize_handles_none_and_nan():
    assert normalize_arabic(None) == ""
    assert normalize_arabic(float("nan")) == ""


def test_split_names_arabic_comma():
    names, amb = split_names("أحمد زكي، محمد هنيدي")
    assert names == ["أحمد زكي", "محمد هنيدي"]
    assert amb is False


def test_split_names_spaced_waw():
    names, amb = split_names("وليد طاهر و سعيد صالح")
    assert names == ["وليد طاهر", "سعيد صالح"]
    assert amb is False


def test_split_names_unspaced_waw_ambiguous():
    names, amb = split_names("محمود ياسين ومحمد منير")
    assert amb is True
    assert names == ["محمود ياسين", "محمد منير"]


def test_split_names_keeps_waw_initial_names():
    names, amb = split_names("وليد طاهر")
    assert names == ["وليد طاهر"]
    assert amb is False


def test_split_names_strips_footnotes_and_prefixes():
    names, amb = split_names("بطولة: أحمد زكي[1]، محمد هنيدي")
    assert names == ["أحمد زكي", "محمد هنيدي"]


def test_split_names_mixed_delimiters_and_dedup():
    names, amb = split_names("أحمد زكي, محمد هنيدي & أحمد زكي")
    assert names == ["أحمد زكي", "محمد هنيدي"]


def test_split_names_empty():
    names, amb = split_names("")
    assert names == []
    assert amb is False


def test_map_genre_arabic():
    g, u = map_genre("دراما")
    assert g == ["drama"]
    assert u == []


def test_map_genre_english():
    g, u = map_genre("Comedy")
    assert g == ["comedy"]
    assert u == []


def test_map_genre_compound():
    g, u = map_genre("Romantic drama")
    assert set(g) == {"drama", "romance"}
    assert u == []


def test_map_genre_separators():
    g, u = map_genre("أكشن / تشويق")
    assert set(g) == {"action", "thriller"}
    assert u == []


def test_map_genre_unmapped():
    g, u = map_genre("somethingweird")
    assert g == []
    assert u == ["somethingweird"]


def test_map_genre_empty():
    g, u = map_genre("")
    assert g == []
    assert u == []


def test_strip_footnotes():
    assert strip_footnotes("الأرض[1]") == "الأرض"


def test_extract_year_in_parens():
    assert extract_year_in_parens("الأرض (1969)") == 1969
    assert extract_year_in_parens("الأرض") is None


def test_has_arabic():
    assert has_arabic("الأرض") is True
    assert has_arabic("The Land") is False


def test_title_flags():
    assert is_short_film("فيلم قصير") is True
    assert is_documentary("وثائقي") is True
    assert is_documentary("Drama") is False

# ---------- regressions ----------

@pytest.mark.parametrize("raw, genres, unmapped", [
    ("Drama, Sci-Fi", ["drama", "sci-fi"], []),
    ("Romantic-comedy", ["romance", "comedy"], []),
    ("Political / Drama", ["drama"], ["political"]),
    ("Comedy, Biography, Xyz", ["comedy", "biography"], ["xyz"]),
    ("Drama film", ["drama"], []),
    ("دراما وكوميديا", ["drama", "comedy"], []),
    ("دراما، رسوم متحركة", ["drama", "animation"], []),
])
def test_map_genre_keeps_every_token(raw, genres, unmapped):
    assert map_genre(raw) == (genres, unmapped)


def test_every_genre_key_is_reachable():
    assert [k for k, v in GENRE_MAP.items() if map_genre(k) != ([v], [])] == []


@pytest.mark.parametrize("raw, expected, ambiguous", [
    ("محمود ياسين، وحيد حامد", ["محمود ياسين", "وحيد حامد"], False),
    ("أحمد وفيق", ["أحمد وفيق"], False),
    ("أحمد زكي ووحيد حامد", ["أحمد زكي", "وحيد حامد"], True),
    ("عمرو واكد ومنى زكي", ["عمرو واكد", "منى زكي"], True),
])
def test_split_names_waw_names(raw, expected, ambiguous):
    assert split_names(raw) == (expected, ambiguous)


def test_changelog_rerun_replaces_own_rows_only(tmp_path):
    path = tmp_path / "cleaning_changelog.csv"
    broken = "الأرض".encode("utf-8").decode("latin-1")
    pd.DataFrame([
        {"step": 1, "column": "x", "rule": "teammate", "rows_affected": 5, "before_after_example": "a"},
        {"step": 3, "column": "genre_raw", "rule": "r", "rows_affected": 1, "before_after_example": broken},
    ]).to_csv(path, index=False, encoding="utf-8-sig")
    row = {"step": 3, "column": "genre_raw", "rule": "r", "rows_affected": 2, "before_after_example": "دراما → drama"}
    append_changelog(path, [row])
    append_changelog(path, [row])
    df = pd.read_csv(path, encoding="utf-8-sig")
    assert df["rule"].tolist() == ["teammate", "r"]
    assert df["before_after_example"].tolist() == ["a", "دراما → drama"]


def test_changelog_empty_file_is_handled(tmp_path):
    path = tmp_path / "cleaning_changelog.csv"
    path.touch()
    append_changelog(path, [{"step": 3, "column": "genre_raw", "rule": "r", "rows_affected": 1, "before_after_example": "x"}])
    assert len(pd.read_csv(path, encoding="utf-8-sig")) == 1
