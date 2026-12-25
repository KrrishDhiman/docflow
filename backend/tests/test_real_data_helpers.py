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


def test_wilson_interval_is_honest_for_small_samples() -> None:
    from real_data import wilson

    lo, hi = wilson(46, 47)
    assert 0.88 < lo < 0.90 and hi > 0.99
    lo0, hi0 = wilson(0, 11)  # zero wrong out of 11 is NOT "zero risk"
    assert lo0 < 1e-9 and 0.2 < hi0 < 0.3
    assert wilson(0, 0) == (0.0, 1.0)


def test_prepare_sroie_skips_excluded_documents_and_tags_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    import prepare_real

    src = tmp_path / "src"
    src.mkdir()
    for n in range(6):
        (src / f"r{n}.jpg").write_bytes(b"x")
        (src / f"r{n}.txt").write_text(
            json.dumps({"company": f"SHOP {n}", "date": "01/02/2018", "total": "9.50"})
        )
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(prepare_real, "OUT", out)
    monkeypatch.setattr(prepare_real, "ID_TAG", "f")
    monkeypatch.setattr(prepare_real, "EXCLUDE", {"sroie_r0.jpg", "sroie_r1.jpg"})
    items: list[dict[str, object]] = []
    prepare_real.prepare_sroie(src, 10, items)
    names = {i["relative_path"] for i in items}
    assert len(items) == 4
    assert not names & {"sroie_r0.jpg", "sroie_r1.jpg"}
    assert all(str(i["id"]).startswith("sroie-f") for i in items)


def test_export_sroie_skips_rows_already_used(tmp_path: Path) -> None:
    import json

    from export_sroie_hf import export_rows
    from PIL import Image

    rows = [
        {"image": Image.new("RGB", (8, 8)), "entities": {"company": f"SHOP {i}", "total": "1.00"}}
        for i in range(10)
    ]
    out = tmp_path / "more"
    assert export_rows(rows, out, skip=4, n=3) == 3
    names = sorted(p.name for p in out.glob("*.jpg"))
    assert names == ["hf0004.jpg", "hf0005.jpg", "hf0006.jpg"]
    assert json.loads((out / "hf0004.txt").read_text())["company"] == "SHOP 4"


def test_prepare_sroie_drops_receipts_whose_labels_match_a_used_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    import prepare_real

    src = tmp_path / "src"
    src.mkdir()
    for n, shop in enumerate(["A", "A", "B"]):  # r0 and r1 are the same receipt scanned twice
        (src / f"r{n}.jpg").write_bytes(b"x")
        (src / f"r{n}.txt").write_text(
            json.dumps({"company": shop, "date": "01/02/2018", "total": "9.50"})
        )
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(prepare_real, "OUT", out)
    monkeypatch.setattr(prepare_real, "EXCLUDE", set())
    monkeypatch.setattr(prepare_real, "EXCLUDE_SROIE_LABELS", {("B", "2018-02-01", 9.5)})
    items: list[dict[str, object]] = []
    prepare_real.prepare_sroie(src, 10, items)
    assert len(items) == 1  # B was used before; the duplicate A is kept only once
