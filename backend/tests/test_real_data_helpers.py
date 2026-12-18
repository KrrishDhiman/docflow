"""Amount/date parsing and scoring used by the real-data eval."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))
from real_data import normalize_date, parse_amount, score_fields, vendor_match  # noqa: E402


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("60.000", 60000.0),
        ("1.500.000", 1500000.0),
        ("45,000", 45000.0),
        ("1,234.50", 1234.5),
        ("1.234,50", 1234.5),
        ("RM 12.30", 12.3),
        ("12,5", 12.5),
        ("9.90", 9.9),
        ("abc", None),
        (None, None),
    ],
)
def test_parse_amount(raw: str | None, want: float | None) -> None:
    assert parse_amount(raw) == want


def test_normalize_date_is_day_first() -> None:
    assert normalize_date("25/12/2018") == "2018-12-25"
    assert normalize_date("03/04/2018") == "2018-04-03"
    assert normalize_date("2018-12-25") == "2018-12-25"
    assert normalize_date("nonsense") is None


def test_scoring_only_checks_labelled_fields() -> None:
    got = {"vendor": "Acme Sdn. Bhd.", "date": "2018-12-25", "total": 12.3, "currency": "MYR"}
    assert score_fields(got, {"total": "12.30"}) == {"total": True}
    res = score_fields(got, {"vendor": "ACME SDN BHD", "date": "25/12/2018", "total": 12.4})
    assert res == {"vendor": True, "date": True, "total": False}
    assert not vendor_match("", "x")
