"""
Role 3 — Text and pattern features
Aligned to config.yaml (no personal twist).
- Arabic normalization, cast/director name splitting, genre mapping
- long tables + review file + unmapped rejected rows + changelog rows
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ARABIC_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")
TATWEEL = "\u0640"
DIGITS_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

GENRE_MAP = {
    "دراما": "drama", "drama": "drama",
    "كوميدي": "comedy", "كوميديا": "comedy", "comedy": "comedy",
    "رومانسي": "romance", "رومانسية": "romance", "romance": "romance", "romantic": "romance",
    "أكشن": "action", "اكشن": "action", "action": "action",
    "تشويق": "thriller", "إثارة": "thriller", "اثارة": "thriller", "thriller": "thriller",
    "رعب": "horror", "horror": "horror",
    "موسيقي": "musical", "موسيقى": "musical", "استعراضي": "musical", "musical": "musical",
    "تاريخي": "historical", "historical": "historical",
    "وثائقي": "documentary", "documentary": "documentary",
    "حربي": "war", "war": "war",
    "جريمة": "crime", "crime": "crime",
    "عائلي": "family", "family": "family",
    "مغامرات": "adventure", "adventure": "adventure",
    "فانتازيا": "fantasy", "fantasy": "fantasy",
    "رسوم متحركة": "animation", "animation": "animation",
    "غموض": "mystery", "mystery": "mystery",
    "سيرة ذاتية": "biography", "biography": "biography",
    "خيال علمي": "sci-fi", "sci-fi": "sci-fi", "sci fi": "sci-fi",
    "قصير": "short", "short": "short",
}


def normalize_arabic(text) -> str:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    s = str(text)
    s = ARABIC_DIACRITICS.sub("", s)
    s = (s.replace("أ", "ا").replace("إ", "ا")
           .replace("آ", "ا").replace("ٱ", "ا"))
    s = s.replace("ة", "ه").replace("ى", "ي")
    s = s.replace(TATWEEL, "")
    s = s.translate(DIGITS_TRANS)
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"[،؛؟!.,:;\"'()\-–—/]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _strip_prefixes(s: str) -> str:
    return re.sub(
        r"^(?:بطولة|إخراج|تأليف|تمثيل|من|with|and|starring)\s*(?::\s*|\s+)",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()

def split_names(cell_text):
    """Return (names_list, is_ambiguous)."""
    if cell_text is None or (isinstance(cell_text, float) and pd.isna(cell_text)):
        return [], False

    s = re.sub(r"\[[^\]]*\]", "", str(cell_text))
    s = re.sub(r"\([^)]*\)", "", s)
    s = _strip_prefixes(s)
    if not s.strip():
        return [], False

    # Normalize explicit separators
    s = re.sub(r"[،;؛/&]", ",", s)

    ambiguous = False

    # Case 1: spaced waw on both sides: "X و Y" -> "X, Y" (safe)
    s = re.sub(r"\s+و\s+", ", ", s)

    # Case 2: waw glued to the next word: "X ومحمد" (space before, none after)
    #   Heuristic: split at the boundary, but flag as ambiguous for review
    if re.search(r"\s+و\S", s):
        candidate = re.sub(r"\s+و(?=\S)", ", ", s)
        parts = [p.strip() for p in candidate.split(",") if p.strip()]
        if len(parts) > 1 and all(len(p) >= 3 for p in parts):
            ambiguous = True
            s = candidate

    names = [re.sub(r"\s+", " ", n).strip() for n in s.split(",")]
    names = [n for n in names if n]
    return list(dict.fromkeys(names)), ambiguous


def map_genre(raw):
    """Return (canonical_list, unmapped_list)."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return [], []

    s = normalize_arabic(raw).lower()
    tokens = re.split(r"[,/&\-]|\band\b", s)

    canonical, unmapped = [], []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        if tok in GENRE_MAP:
            canonical.append(GENRE_MAP[tok])
        else:
            words = tok.split()
            matched = [GENRE_MAP[w] for w in words if w in GENRE_MAP]
            if matched:
                canonical.extend(matched)
            else:
                unmapped.append(tok)

    return list(dict.fromkeys(canonical)), list(dict.fromkeys(unmapped))


# regex / keyword helpers
def strip_footnotes(s: str) -> str:
    return re.sub(r"\[[^\]]*\]", "", str(s or ""))


def extract_year_in_parens(title: str):
    m = re.search(r"\((\d{4})\)", str(title or ""))
    return int(m.group(1)) if m else None


def has_arabic(s: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", str(s or "")))


def is_short_film(title: str) -> bool:
    t = str(title or "")
    return "قصير" in t or "short film" in t.lower()


def is_documentary(title: str) -> bool:
    t = str(title or "")
    return "وثائقي" in t or "documentary" in t.lower()


# ---------- changelog ----------

def append_changelog(path: Path, rows: list[dict]) -> None:
    cols = ["step", "column", "rule", "rows_affected", "before_after_example"]
    df_new = pd.DataFrame(rows, columns=cols)
    if path.exists():
        df_old = pd.read_csv(path)
        df = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df = df_new
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


# ---------- driver ----------

def build_text_outputs(cfg: dict):
    interim = Path(cfg["paths"]["interim_folder"])
    rejected = Path(cfg["paths"]["rejected_folder"])
    reports = Path(cfg["paths"]["figures_folder"]).parent
    parsed_in = Path(cfg["paths"]["wikipedia_parsed_file"])
    cleaned_out = Path(cfg["paths"]["wikipedia_cleaned_file"])

    for d in (interim, rejected, reports):
        d.mkdir(parents=True, exist_ok=True)

    parsed = pd.read_csv(parsed_in)

    parsed["title_ar_norm"] = parsed["title_ar_raw"].map(normalize_arabic)
    parsed["title_en_norm"] = parsed["title_en_raw"].map(normalize_arabic).str.lower()

    person_rows, genre_rows, review_rows, unmapped_rows = [], [], [], []
    split_count, amb_count = 0, 0
    genre_count, unmapped_count = 0, 0

    for _, row in parsed.iterrows():
        uid = row["row_uid"]
        year = row.get("source_year", "")

        for role, col in [("director", "director_raw"), ("cast", "cast_raw")]:
            names, amb = split_names(row.get(col, ""))
            split_count += len(names)
            if amb:
                amb_count += 1
                review_rows.append({
                    "row_uid": uid, "column": col,
                    "raw_cell": row.get(col, ""),
                    "proposed_split": " | ".join(names),
                    "decision": "pending",
                })
            for n in names:
                person_rows.append({
                    "row_uid": uid, "source_year": year,
                    "film_title_ar": row.get("title_ar_raw", ""),
                    "role": role,
                    "person_name_raw": n,
                    "person_name_norm": normalize_arabic(n),
                })

        canon, unmapped = map_genre(row.get("genre_raw", ""))
        genre_count += len(canon)
        for g in canon:
            genre_rows.append({
                "row_uid": uid, "source_year": year,
                "genre": g, "genre_raw": row.get("genre_raw", ""),
            })
        for u in unmapped:
            unmapped_count += 1
            unmapped_rows.append({
                "row_uid": uid, "source_year": year,
                "token": u, "genre_raw": row.get("genre_raw", ""),
                "reject_reason": "genre_unmapped",
            })

    parsed.to_csv(cleaned_out, index=False)
    pd.DataFrame(person_rows).to_csv(interim / "film_person_wiki.csv", index=False)
    pd.DataFrame(genre_rows).to_csv(interim / "film_genre_wiki.csv", index=False)
    pd.DataFrame(review_rows).to_csv(interim / "name_split_review.csv", index=False)
    pd.DataFrame(unmapped_rows).to_csv(rejected / "genre_unmapped.csv", index=False)

    gm = (
        parsed[["genre_raw"]].dropna()
        .assign(canonical=lambda d: d["genre_raw"].map(lambda x: "|".join(map_genre(x)[0])))
        .value_counts().reset_index(name="count")
    )
    gm.to_csv(interim / "genre_mapping.csv", index=False)

    append_changelog(reports / "cleaning_changelog.csv", [
        {
            "step": 3,
            "column": "title_ar, title_en, cast, director",
            "rule": "normalize_arabic (tashkeel/alef/teh-marbuta/digits/footnotes)",
            "rows_affected": int(len(parsed)),
            "before_after_example": "الأرض → الارض",
        },
        {
            "step": 3,
            "column": "director_raw, cast_raw",
            "rule": "split_names (commas + spaced-waw; unspaced-waw flagged ambiguous)",
            "rows_affected": split_count,
            "before_after_example": "أحمد زكي، محمد هنيدي → [أحمد زكي, محمد هنيدي]",
        },
        {
            "step": 3,
            "column": "genre_raw",
            "rule": "map_genre to fixed list; unmapped rejected",
            "rows_affected": genre_count,
            "before_after_example": "دراما → drama; Romantic drama → drama|romance",
        },
    ])

    return parsed


if __name__ == "__main__":
    from src.scraping import load_config
    build_text_outputs(load_config())