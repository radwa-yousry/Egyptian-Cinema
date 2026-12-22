"""
Role 3 — Text and pattern features
Aligned to config.yaml (no personal twist).
- Arabic normalization, cast/director name splitting, genre mapping
- long tables + review file + unmapped rejected rows + changelog rows
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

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
    "خيال علمي": "sci-fi", "sci-fi": "sci-fi", "sci fi": "sci-fi", "science fiction": "sci-fi",
    "قصير": "short", "short": "short",
}
# words that carry no genre, so they are not reported as unmapped
GENRE_FILLER = {"film", "films", "movie", "فيلم"}

# Names that really start with waw, so the waw is not "and"
WAW_NAMES = {
    "وحيد", "وليد", "وفيق", "وفاء", "وائل", "وجدي", "وجدى", "وجيه", "وجيدة", "وسام",
    "وسيم", "وداد", "ودود", "وهبي", "وهبى", "وهبة", "وهبه", "وهيب", "وهيبة", "وهدان",
    "وردة", "ورده", "والي", "والى", "وصفي", "وصفى", "واصف", "ولاء", "وئام", "وديع",
    "وجدان", "ونيس", "ونوس", "واكد", "وسيلة", "وطفي", "وطفى", "وثاب", "ولي", "وعد",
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


# genre lookup with keys normalized the same way as the text
_GENRE_LOOKUP = {normalize_arabic(k).lower(): v for k, v in GENRE_MAP.items()}
_GENRE_MAX_WORDS = max(len(k.split()) for k in _GENRE_LOOKUP)
# waw + a word that is not a known waw name
_GLUED_WAW = re.compile(
    r"\s+و(?=\S)(?!(?:" + "|".join(sorted(w[1:] for w in WAW_NAMES)) + r")(?![\u0600-\u06FF]))"
)


def _strip_prefixes(s: str) -> str:
    """Strip role prefixes only at start, requiring ':' or whitespace after."""
    return re.sub(
        r"^(?:بطولة|إخراج|تأليف|تمثيل|من|with|and|starring)\s*(?::\s*|\s+)",
        "", s, flags=re.IGNORECASE,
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

    # explicit separators -> comma
    s = re.sub(r"[،;؛/&]", ",", s)

    # spaced waw on both sides: "X و Y" -> comma
    s = re.sub(r"\s+و\s+", ", ", s)

    ambiguous = False
    # glued waw with space before: "X ومحمد" -> split, flag ambiguous
    # (names that start with waw, e.g. "وحيد حامد" or "أحمد وفيق", are left whole)
    if _GLUED_WAW.search(s):
        candidate = _GLUED_WAW.sub(", ", s)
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

    # split before normalizing, because normalizing removes the separators
    text = strip_footnotes(raw)
    tokens = re.split(r"[,،;؛/&|\n]|\band\b|\s+و\s+", text, flags=re.IGNORECASE)

    canonical, unmapped = [], []
    for tok in tokens:
        words = normalize_arabic(tok).lower().split()
        left, i = [], 0
        while i < len(words):
            # longest phrase first, so "sci fi" wins over single words
            for size in range(min(_GENRE_MAX_WORDS, len(words) - i), 0, -1):
                phrase = " ".join(words[i:i + size])
                genre = _GENRE_LOOKUP.get(phrase)
                if genre is None and phrase.startswith("و"):
                    genre = _GENRE_LOOKUP.get(phrase[1:])  # "دراما وكوميديا"
                if genre:
                    canonical.append(genre)
                    i += size
                    break
            else:
                if words[i] not in GENRE_FILLER:
                    left.append(words[i])
                i += 1
        if left:
            unmapped.append(" ".join(left))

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

def _is_mojibake(value) -> bool:
    """True for Arabic that was saved as UTF-8 and read as cp1252 (e.g. "Ø§Ù„")."""
    return len(re.findall(r"[ØÙÚÛ][^\sA-Za-z]", str(value))) >= 2


def append_changelog(path: Path, rows: list[dict]) -> None:
    """Write this step's rows. Rows with the same step+column are replaced,
    so rerunning does not duplicate them and old broken-Arabic copies go away."""
    cols = ["step", "column", "rule", "rows_affected", "before_after_example"]
    path.parent.mkdir(parents=True, exist_ok=True)
    df_new = pd.DataFrame(rows, columns=cols)
    df = df_new
    if path.exists() and path.stat().st_size > 0:
        df_old = pd.read_csv(path, encoding="utf-8-sig")
        new_keys = set(zip(df_new["step"].astype(str), df_new["column"]))
        keep = [(str(st), c) not in new_keys for st, c in zip(df_old["step"], df_old["column"])]
        df_old = df_old[keep]
        broken = int(df_old["before_after_example"].map(_is_mojibake).sum())
        if broken:
            logger.warning("changelog_broken_arabic rows=%s (written by another step)", broken)
        if len(df_old):
            df = pd.concat([df_old, df_new], ignore_index=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")


# ---------- driver ----------

def build_text_outputs(cfg: dict):
    interim = Path(cfg["paths"]["interim_folder"])
    rejected = Path(cfg["paths"]["rejected_folder"])
    reports = Path(cfg["paths"]["figures_folder"]).parent
    parsed_in = Path(cfg["paths"]["wikipedia_parsed_file"])
    cleaned_out = Path(cfg["paths"]["wikipedia_cleaned_file"])

    for d in (interim, rejected, reports):
        d.mkdir(parents=True, exist_ok=True)

    parsed = pd.read_csv(parsed_in, encoding="utf-8-sig")

    parsed["title_ar_norm"] = parsed["title_ar_raw"].map(normalize_arabic)
    parsed["title_en_norm"] = parsed["title_en_raw"].map(normalize_arabic).str.lower()

    person_rows, genre_rows, review_rows, unmapped_rows = [], [], [], []
    split_count = 0
    genre_count = 0

    for _, row in parsed.iterrows():
        uid = row["row_uid"]
        year = row.get("source_year", "")

        for role, col in [("director", "director_raw"), ("cast", "cast_raw")]:
            names, amb = split_names(row.get(col, ""))
            split_count += len(names)
            if amb:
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
            unmapped_rows.append({
                "row_uid": uid, "source_year": year,
                "token": u, "genre_raw": row.get("genre_raw", ""),
                "reject_reason": "genre_unmapped",
            })

    parsed.to_csv(cleaned_out, index=False, encoding="utf-8-sig")
    pd.DataFrame(person_rows, columns=["row_uid", "source_year", "film_title_ar", "role", "person_name_raw", "person_name_norm"]).to_csv(
        interim / "film_person_wiki.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(genre_rows, columns=["row_uid", "source_year", "genre", "genre_raw"]).to_csv(
        interim / "film_genre_wiki.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(review_rows, columns=["row_uid", "column", "raw_cell", "proposed_split", "decision"]).to_csv(
        interim / "name_split_review.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(unmapped_rows, columns=["row_uid", "source_year", "token", "genre_raw", "reject_reason"]).to_csv(
        rejected / "genre_unmapped.csv", index=False, encoding="utf-8-sig"
    )

    # genre mapping summary (safe on empty)
    gm_counts = {}
    for raw_val in parsed["genre_raw"].fillna(""):
        if str(raw_val).strip():
            canon_join = "|".join(map_genre(raw_val)[0])
            key = (str(raw_val), canon_join)
            gm_counts[key] = gm_counts.get(key, 0) + 1
    gm = pd.DataFrame(
        [{"genre_raw": k[0], "canonical": k[1], "count": v} for k, v in gm_counts.items()],
        columns=["genre_raw", "canonical", "count"],
    )
    gm.to_csv(interim / "genre_mapping.csv", index=False, encoding="utf-8-sig")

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