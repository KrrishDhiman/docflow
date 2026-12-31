"""Export SROIE receipts from the public Hugging Face copy into a folder of <name>.jpg + <name>.txt.

    python evals/export_sroie_hf.py --out "C:\\path\\to\\sroie_more" --skip 35 --n 140

Why: the first set (real_50) used the first 35 rows of this dataset's 'test' split. Skipping those
rows (--skip 35) guarantees the fresh set never contains a receipt that was used to find or fix
problems. The folder this writes is then given to prepare_real.py --sroie-dir.

Dataset: jsdnrs/ICDAR2019-SROIE (CC BY 4.0). Only public data; never put private bills here.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def export_rows(rows: Iterable[dict[str, Any]], out: Path, skip: int, n: int) -> int:
    """Write rows[skip : skip + n] as hf<index>.jpg + hf<index>.txt. Returns how many were written."""
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    for i, row in enumerate(rows):
        if i < skip:
            continue
        if written >= n:
            break
        entities = row["entities"]
        text = entities if isinstance(entities, str) else json.dumps(entities)
        row["image"].convert("RGB").save(out / f"hf{i:04d}.jpg", quality=95)
        (out / f"hf{i:04d}.txt").write_text(text, encoding="utf-8")
        written += 1
    return written


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--skip", type=int, default=35, help="rows already used by the first set")
    ap.add_argument("--n", type=int, default=140, help="how many to export (extra is fine)")
    ap.add_argument("--split", default="test")
    a = ap.parse_args()

    from datasets import load_dataset  # type: ignore[import-not-found]

    ds = load_dataset("jsdnrs/ICDAR2019-SROIE", split=a.split, streaming=True)
    count = export_rows(ds, a.out, a.skip, a.n)
    print(f"Wrote {count} receipts (rows {a.skip}..{a.skip + count - 1}) to {a.out}")
    if count < a.n:
        print("Fewer than asked: the dataset has no more rows in this split.")


if __name__ == "__main__":
    main()
