"""Build evals/data/real_50/ from public datasets. Run on your own machine (needs internet).

    pip install datasets pillow
    python evals/prepare_real.py --cord 15 --sroie-dir PATH/TO/SROIE --sroie 25 \
        --invoice-dir PATH/TO/INVOICE_IMAGES --invoices 10

Fresh set (documents the code was never tuned on; none of the first 47 are picked):
    python evals/prepare_real.py --out real_fresh --seed 7 --exclude evals/data/real_50/labels.json \
        --cord 20 --sroie-dir PATH/TO/SROIE --sroie 100

Sources and licences (credit them in the README):
  CORD v2      CC BY 4.0, https://github.com/clovaai/cord  (HF: naver-clova-ix/cord-v2)
  SROIE 2019   ICDAR 2019 competition data; check the licence of the copy you download
  RVL-CDIP     IIT-CDIP / Legacy Tobacco Documents Library terms (invoices have no field labels;
               you label them by hand in invoice_labels.csv)
Only public datasets. Never put your own or anyone's private bills here.

SROIE folder layout expected: <dir>/*.jpg and <dir>/<same name>.txt (JSON with company, date,
address, total), as in the official task 3 download.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
from pathlib import Path
from typing import Any

from real_data import parse_amount

DATA_ROOT = Path(__file__).resolve().parent / "data"
OUT = DATA_ROOT / "real_50"
SEED = 42
ID_TAG = ""  # "f" for the fresh set, so its ids never clash with the first 47 documents
EXCLUDE: set[str] = set()  # relative_path names already used elsewhere
# (vendor, date, total) of SROIE receipts already used: the same receipt scanned twice must not leak
EXCLUDE_SROIE_LABELS: set[tuple[Any, Any, Any]] = set()


def _add(
    items: list[dict[str, Any]], source: str, name: str, mime: str, labels: dict[str, Any]
) -> None:
    if labels:
        items.append(
            {
                "id": f"{source}-{ID_TAG}{len(items):03d}",
                "source": source,
                "relative_path": name,
                "mime_type": mime,
                "labels": labels,
            }
        )


def prepare_cord(n: int, items: list[dict[str, Any]]) -> None:
    from datasets import load_dataset  # type: ignore[import-not-found]

    ds = load_dataset("naver-clova-ix/cord-v2", split="test")
    idx = list(range(len(ds)))
    random.Random(SEED).shuffle(idx)
    kept = 0
    for i in idx:
        if kept >= n:
            break
        gt = json.loads(ds[i]["ground_truth"]).get("gt_parse", {})
        total = parse_amount((gt.get("total") or {}).get("total_price"))
        if total is None:
            continue
        name = f"cord_{i:04d}.png"
        if name in EXCLUDE:
            continue
        ds[i]["image"].convert("RGB").save(OUT / name)
        # CORD removed store name and date, so only the total is scored. Currency is unlabelled.
        _add(items, "cord", name, "image/png", {"total": total})
        kept += 1


def prepare_sroie(src: Path, n: int, items: list[dict[str, Any]]) -> None:
    from real_data import normalize_date

    files = sorted(p for p in src.glob("*.jpg") if p.with_suffix(".txt").exists())
    random.Random(SEED).shuffle(files)
    kept = 0
    for img in files:
        if kept >= n:
            break
        try:
            raw = json.loads(img.with_suffix(".txt").read_text(encoding="utf-8", errors="ignore"))
        except json.JSONDecodeError:
            continue
        labels: dict[str, Any] = {}
        if raw.get("company"):
            labels["vendor"] = raw["company"]
        if normalize_date(raw.get("date")):
            labels["date"] = normalize_date(raw["date"])
        if parse_amount(raw.get("total")) is not None:
            labels["total"] = parse_amount(raw["total"])
        if "total" not in labels:
            continue
        name = f"sroie_{img.stem}.jpg"
        if name in EXCLUDE:
            continue
        triple = (labels.get("vendor"), labels.get("date"), labels.get("total"))
        if triple in EXCLUDE_SROIE_LABELS:  # same receipt as one already used (or already picked)
            continue
        EXCLUDE_SROIE_LABELS.add(triple)
        shutil.copy(img, OUT / name)
        _add(items, "sroie", name, "image/jpeg", labels)
        kept += 1


def prepare_invoices(src: Path, n: int) -> None:
    """Copy n invoice images and write a CSV you fill in by hand (vendor, date, total...)."""
    files = sorted(
        p for p in src.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
    )
    random.Random(SEED).shuffle(files)
    path = OUT / "invoice_labels.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "vendor", "invoice_number", "date_YYYY-MM-DD", "currency", "total"])
        for f in files[:n]:
            name = f"inv_{f.stem}.png"
            from PIL import Image

            Image.open(f).convert("RGB").save(OUT / name)
            w.writerow([name, "", "", "", "", ""])
    print(
        f"Fill in {path} (leave a cell empty if unreadable), then run: python evals/prepare_real.py --finish"
    )


def finish_invoices(items: list[dict[str, Any]]) -> None:
    path = OUT / "invoice_labels.csv"
    if not path.exists():
        return
    for row in csv.DictReader(path.open(encoding="utf-8")):
        labels: dict[str, Any] = {}
        if row["vendor"].strip():
            labels["vendor"] = row["vendor"].strip()
        if row["invoice_number"].strip():
            labels["invoice_number"] = row["invoice_number"].strip()
        if row["date_YYYY-MM-DD"].strip():
            labels["date"] = row["date_YYYY-MM-DD"].strip()
        if row["currency"].strip():
            labels["currency"] = row["currency"].strip().upper()
        if parse_amount(row["total"]) is not None:
            labels["total"] = parse_amount(row["total"])
        _add(items, "invoice", row["file"], "image/png", labels)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cord", type=int, default=0)
    ap.add_argument("--sroie-dir", type=Path)
    ap.add_argument("--sroie", type=int, default=0)
    ap.add_argument("--invoice-dir", type=Path)
    ap.add_argument("--invoices", type=int, default=0)
    ap.add_argument(
        "--finish", action="store_true", help="read invoice_labels.csv into labels.json"
    )
    ap.add_argument("--seed", type=int, default=42, help="shuffle seed")
    ap.add_argument(
        "--out", default="real_50", help="folder name under evals/data (use real_fresh for the fresh set)"
    )
    ap.add_argument(
        "--exclude",
        type=Path,
        action="append",
        default=[],
        help="labels.json of a set already used; its documents are never picked (repeatable)",
    )
    a = ap.parse_args()

    global OUT, SEED, ID_TAG
    SEED = a.seed
    OUT = DATA_ROOT / a.out
    if a.out != "real_50":
        ID_TAG = "f"
    for ex in a.exclude:
        used = json.loads(ex.read_text(encoding="utf-8"))
        EXCLUDE.update(i["relative_path"] for i in used)
        EXCLUDE_SROIE_LABELS.update(
            (i["labels"].get("vendor"), i["labels"].get("date"), i["labels"].get("total"))
            for i in used
            if i["source"] == "sroie"
        )

    OUT.mkdir(parents=True, exist_ok=True)
    labels_file = OUT / "labels.json"
    items: list[dict[str, Any]] = (
        [i for i in json.loads(labels_file.read_text()) if i["source"] != "invoice"]
        if a.finish and labels_file.exists()
        else []
    )
    if a.cord:
        prepare_cord(a.cord, items)
    if a.sroie_dir and a.sroie:
        prepare_sroie(a.sroie_dir, a.sroie, items)
    if a.invoice_dir and a.invoices:
        prepare_invoices(a.invoice_dir, a.invoices)
    if a.finish:
        finish_invoices(items)
    # Half of each source is for choosing any thresholds, the other half is only for testing them.
    seen: dict[str, int] = {}
    for it in items:
        n = seen.get(it["source"], 0)
        it["split"] = "calibrate" if n % 2 == 0 else "test"
        seen[it["source"]] = n + 1
    labels_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
    by_src: dict[str, int] = {}
    for i in items:
        by_src[i["source"]] = by_src.get(i["source"], 0) + 1
    print(f"{len(items)} labelled documents in {OUT}: {by_src}")


if __name__ == "__main__":
    main()
