"""Read channel exports: CSV / TSV / Excel, US or EU number formats, many date formats.

Every reader returns text columns; amounts and dates are converted with
``parse_amounts`` and ``parse_dates`` so one odd value never breaks a file.
Adapted from the Delivery Performance Analyzer and Marketplace Profit Analyzer readers.
"""

from __future__ import annotations

import csv
import gzip
import io
import re
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

ENCODINGS: tuple[str, ...] = ("utf-8-sig", "cp1252", "latin-1")
DELIMITERS: str = ",;\t|"
NA_TOKENS = {"", "nan", "nat", "none", "null", "na", "n/a", "-", "--"}

_XLSX_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"
_GZIP_MAGIC = b"\x1f\x8b"


class ReaderError(ValueError):
    """A problem the user must fix; the message is shown in the app as-is."""


Source = bytes | str | Path | io.IOBase


def to_bytes(source: Source) -> bytes:
    """Raw bytes from a path, bytes, or a file-like object (e.g. Streamlit's UploadedFile)."""
    if isinstance(source, (str, Path)):
        with open(source, "rb") as fh:
            return fh.read()
    if isinstance(source, bytes):
        return source
    raw = source.read()
    return raw.encode("utf-8") if isinstance(raw, str) else raw


def decode_bytes(raw: bytes) -> str:
    """Decode file bytes: UTF-8 first, then Windows-1252, then Latin-1."""
    for enc in ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def detect_delimiter(text: str) -> str:
    """Pick the delimiter from the header line: the candidate that occurs most often there."""
    first = text.splitlines()[0] if text else ""
    counts = {d: first.count(d) for d in DELIMITERS}
    best = max(counts, key=counts.get)
    if counts[best]:
        return best
    try:
        return csv.Sniffer().sniff("\n".join(text.splitlines()[:50]), delimiters=DELIMITERS).delimiter
    except csv.Error:
        return ","


def read_table(source: Source, sheet: str | int = 0) -> pd.DataFrame:
    """Read a CSV/TSV (plain or .gz) or an .xlsx sheet with every cell as text (decided by content, not name)."""
    raw = to_bytes(source)
    if raw[:2] == _GZIP_MAGIC:
        try:
            raw = gzip.decompress(raw)
        except OSError as e:
            raise ReaderError(f"The compressed file could not be opened ({e}).") from e
    if not raw.strip():
        raise ReaderError("The file is empty.")
    if raw[:4] == _OLE_MAGIC:
        raise ReaderError("This looks like an old .xls or password-protected workbook. "
                          "Save it as .xlsx or CSV and upload it again.")
    if raw[:4] == _XLSX_MAGIC:
        try:
            df = pd.read_excel(io.BytesIO(raw), sheet_name=sheet, dtype=str, keep_default_na=False,
                               engine="openpyxl")
        except Exception as e:  # damaged or non-Excel zip
            raise ReaderError(f"The file could not be read as an Excel workbook ({e}).") from e
    else:
        text = decode_bytes(raw)
        try:
            df = pd.read_csv(io.StringIO(text), sep=detect_delimiter(text), dtype=str,
                             keep_default_na=False, quoting=csv.QUOTE_MINIMAL)
        except (pd.errors.ParserError, ValueError) as e:
            raise ReaderError(f"The file could not be read as CSV/TSV ({e}).") from e
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed:")]]
    if df.empty or df.shape[1] < 2:
        raise ReaderError("The file has no data rows or only one column.")
    return df.reset_index(drop=True)


# --- headers ---------------------------------------------------------------------


def normalize_header(name: str) -> str:
    """'Lineitem SKU' -> 'lineitem_sku', 'posted-date-time' -> 'posted_date_time'."""
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", str(name)).lower()
    return "_".join(re.findall(r"[a-z0-9]+", s))


def find_columns(df: pd.DataFrame, wanted: dict[str, Iterable[str]], required: Iterable[str],
                 file_label: str) -> dict[str, str | None]:
    """Map standard names to the file's actual headers via aliases (normalized match).

    Raises ``ReaderError`` naming the missing columns, so the user knows which
    file and which column is the problem.
    """
    by_norm: dict[str, str] = {}
    for col in df.columns:
        by_norm.setdefault(normalize_header(col), col)
    found: dict[str, str | None] = {}
    for std, aliases in wanted.items():
        found[std] = next((by_norm[a] for a in (normalize_header(x) for x in aliases) if a in by_norm), None)
    missing = [std for std in required if found.get(std) is None]
    if missing:
        raise ReaderError(f"{file_label}: column(s) not found: {', '.join(missing)}. "
                          f"Columns in the file: {', '.join(df.columns[:12])}"
                          f"{' ...' if len(df.columns) > 12 else ''}")
    return found


# --- amounts -------------------------------------------------------------------------

_EU_DECIMAL = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{1,2}$|^-?\d+,\d{1,2}$")
_US_DECIMAL = re.compile(r"^-?\d{1,3}(,\d{3})*\.\d{1,2}$|^-?\d+\.\d{1,2}$")


def clean_text(s: pd.Series) -> pd.Series:
    """Strip text and turn NA tokens into missing values."""
    t = s.astype("string").str.strip()
    return t.mask(t.str.lower().isin(NA_TOKENS))


def parse_amounts(s: pd.Series) -> pd.Series:
    """Parse money text in US (1,234.56) or EU (1.234,56 / 95,00) format into floats.

    The decimal separator is decided for the whole column by majority vote over
    values that are unambiguous, then applied to every value. Currency symbols,
    spaces and accounting brackets for negatives are handled. Unparseable
    values become NaN.
    """
    t = clean_text(s)
    t = t.str.replace(r"[^\d,.\-()]", "", regex=True)
    neg = t.str.startswith("(") & t.str.endswith(")")
    t = t.str.strip("()")
    t = t.mask(neg, "-" + t)
    eu_votes = t.str.match(_EU_DECIMAL).sum()
    us_votes = t.str.match(_US_DECIMAL).sum()
    if eu_votes > us_votes:
        t = t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        t = t.str.replace(",", "", regex=False)
    return pd.to_numeric(t, errors="coerce").astype(float)


# --- dates ---------------------------------------------------------------------------

_ISO = ["%Y-%m-%d", "%Y/%m/%d"]
_DAY_FIRST = ["%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%y"]
_MONTH_FIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"]
_TIMES = ["", " %H:%M", " %H:%M:%S", " %I:%M:%S %p", " %I:%M %p"]
_NAMED = ["%b %d, %Y", "%b %d, %Y %I:%M:%S %p", "%d %b %Y", "%d %b %Y %H:%M:%S", "%B %d, %Y"]


def _prepare_dates(s: pd.Series) -> pd.Series:
    """Drop 'T', timezone names/offsets and fractions; keep the local wall-clock time."""
    t = s.str.replace(r"(\d)T(\d)", r"\1 \2", regex=True)
    t = t.str.replace(r"\s*\b(UTC|GMT|PST|PDT|EST|EDT|CET|CEST)\b\s*$", "", regex=True)
    t = t.str.replace(r"(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})$", "", regex=True)
    return t.str.replace(r"\s+", " ", regex=True).str.strip()


def parse_dates(s: pd.Series) -> pd.Series:
    """Parse date text in whichever common format the column uses (best format wins).

    When every value is ambiguous (day and month both <= 12 with slashes), the
    reading that puts the dates closest together wins: sales are recorded day
    by day, so the right format gives neighbouring days and the wrong one gives
    gaps of a month. Dotted dates (24.02.2026) are always read day-first.
    """
    text = clean_text(s)
    present = text.dropna()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    if present.empty:
        return out
    prepared = _prepare_dates(present)
    sample = prepared.sample(min(len(prepared), 2000), random_state=0)

    def rate(fmt: str) -> float:
        return pd.to_datetime(sample, format=fmt, errors="coerce").notna().mean()

    candidates = [f + tm for f in _ISO + _MONTH_FIRST + _DAY_FIRST for tm in _TIMES] + _NAMED
    rates = {f: rate(f) for f in candidates}
    top = max(rates.values())
    tied = [f for f in candidates if rates[f] == top]
    best = tied[0]
    if len(tied) > 1 and top > 0:
        def spread(fmt: str) -> float:
            days = pd.to_datetime(sample, format=fmt, errors="coerce").dropna().drop_duplicates().sort_values()
            return float(days.diff().dt.days.median()) if len(days) > 1 else 0.0
        best = min(tied, key=spread)  # min keeps the first (month-first) on an exact tie
    parsed = pd.to_datetime(prepared, format=best, errors="coerce")
    if parsed.isna().any():  # mixed formats inside one column
        parsed = parsed.fillna(pd.to_datetime(prepared, format="mixed", errors="coerce"))
    out[present.index] = parsed.astype("datetime64[ns]")
    return out
