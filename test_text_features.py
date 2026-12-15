"""Unit tests for Role 3 text and pattern features."""
import pytest
from src.text_features import (
    normalize_arabic,
    split_names,
    map_genre,
    strip_footnotes,
    extract_year_in_parens,
    has_arabic,
    is_short_film,
    is_documentary,
)


# ---------- normalize_arabic ----------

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
    import pandas as pd
    assert normalize_arabic(None) == ""
    assert normalize_arabic(float("nan")) == ""


# ---------- split_names ----------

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
    # Single name starting with و must not be split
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


# ---------- map_genre ----------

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


# ---------- regex / keyword helpers ----------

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