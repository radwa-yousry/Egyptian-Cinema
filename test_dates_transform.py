"""Tests for Role 5. Run: python -m unittest test_dates_transform"""
import unittest

import pandas as pd

from src.dates import one_date_per_film, parse_pageview_months, parse_release_dates
from src.transform import film_genre_table, films_per_decade, films_per_decade_genre


class DateTests(unittest.TestCase):
    def test_precision_and_errors(self):
        values = pd.Series(["1964-04-21T00:00:00Z", "1960-01-01T00:00:00Z", None,
                            "not a date", "1700-05-05T00:00:00Z"])
        out = parse_release_dates(values, 1895, 2026)
        self.assertEqual(list(out["date_precision"]), ["day", "year", "unknown", "unknown", "unknown"])
        self.assertEqual(str(out["release_date_utc"].dt.tz), "UTC")
        self.assertEqual(out["date_error"].dropna().tolist(), ["unparseable_date", "year_out_of_range"])

    def test_one_date_per_film(self):
        values = pd.Series(["1990-01-01T00:00:00Z", "1990-06-02T00:00:00Z", "1992-03-03T00:00:00Z"])
        rows = parse_release_dates(values, 1895, 2026).assign(film_id="Q1")
        picked = one_date_per_film(rows)
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked["release_date_utc"].iloc[0].strftime("%Y-%m-%d"), "1990-06-02")

    def test_pageview_timestamp_is_utc(self):
        out = parse_pageview_months(pd.DataFrame({"timestamp_utc": ["2024030100", None]}))
        self.assertEqual(out["month_utc"].iloc[0].isoformat(), "2024-03-01T00:00:00+00:00")
        self.assertTrue(pd.isna(out["month_utc"].iloc[1]))


class TransformTests(unittest.TestCase):
    def test_three_genres_give_three_rows_and_one_film(self):
        rows = pd.DataFrame({"film_id": ["Q1"] * 3,
                             "genreLabel": ["drama film", "comedy film", "war film"]})
        genres = film_genre_table(rows)
        films = pd.DataFrame({"film_id": ["Q1"], "release_year": pd.array([1995], dtype="Int64")})
        self.assertEqual(len(genres), 3)
        self.assertEqual(films_per_decade(films)["films"].sum(), 1)
        self.assertEqual(films_per_decade_genre(films, genres)["films"].tolist(), [1, 1, 1])


if __name__ == "__main__":
    unittest.main()
