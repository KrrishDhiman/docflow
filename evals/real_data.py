"""Helpers shared by prepare_real.py and real_eval.py: amount/date parsing and field scoring."""

from __future__ import annotations

import difflib
import re
from datetime import datetime
from typing import Any

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n (honest range for small samples)."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


SCORED_FIELDS = ("vendor", "date", "total", "currency", "invoice_number")


def parse_amount(raw: str | float | int | None) -> float | None:
    """'1.500.000' (id), '45,000' (id), '1,234.50' (en), 'RM 12.30' -> float. None if no digits."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = re.sub(r"[^0-9.,]", "", str(raw))
    if not re.search(r"\d", s):
        return None
    # thousands groups only: 1.500.000 / 45,000 / 1,234,567
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
        return float(re.sub(r"[.,]", "", s))
    if "," in s and "." in s:
        # the last separator is the decimal mark
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if re.fullmatch(r"\d+,\d{1,2}", s) else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
    "%d-%b-%y",
)


def normalize_date(raw: str | None) -> str | None:
    """To YYYY-MM-DD. Day-first (the SROIE shops are Malaysian). None if unreadable."""
    if not raw:
        return None
    cleaned = " ".join(raw.strip().split())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _norm_name(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.lower()).split())


def vendor_match(got: str, want: str) -> bool:
    a, b = _norm_name(got), _norm_name(want)
    if not a or not b:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def score_fields(got: dict[str, Any], labels: dict[str, Any]) -> dict[str, bool]:
    """Score only the fields this document has a label for."""
    out: dict[str, bool] = {}
    if "vendor" in labels:
        out["vendor"] = vendor_match(str(got.get("vendor", "")), str(labels["vendor"]))
    if "date" in labels:
        out["date"] = normalize_date(str(got.get("date", ""))) == normalize_date(
            str(labels["date"])
        )
    if "total" in labels:
        g = parse_amount(got.get("total"))
        w = parse_amount(labels["total"])
        out["total"] = g is not None and w is not None and abs(g - w) <= 0.05
    if "currency" in labels:
        out["currency"] = str(got.get("currency", "")).upper() == str(labels["currency"]).upper()
    if "invoice_number" in labels:
        out["invoice_number"] = (
            str(got.get("invoice_number", "")).strip().upper()
            == str(labels["invoice_number"]).strip().upper()
        )
    return out
