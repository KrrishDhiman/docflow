"""Run the real public documents (evals/data/real_50) through the live pipeline and report honestly.

    python evals/real_eval.py --rpm 5                # picture + text (default), about 3 calls per document
    python evals/real_eval.py --rpm 5 --mode text    # OCR text only (the old way, for comparison)

Resumable: finished documents are stored in results.jsonl and skipped on the next run.
Writes docs/REAL_RESULTS.md. Uses whatever LLM_PROVIDER / key is in your .env.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from real_data import SCORED_FIELDS, score_fields

from docflow.services.extractor import extract_invoice_plain
from docflow.services.llm import get_llm_provider
from docflow.services.parser import parse_document_bytes, render_page_images

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "real_50"
REPORT = ROOT.parent / "docs" / "REAL_RESULTS.md"


class ThrottledLLM:
    """Wraps an LLM provider so calls are at least 60/rpm seconds apart (free-tier limits)."""

    def __init__(self, inner: Any, rpm: float) -> None:
        self._inner = inner
        self._gap = 60.0 / rpm if rpm > 0 else 0.0
        self._last = 0.0
        self.calls = 0

    def _wait(self) -> None:
        wait = self._last + self._gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.calls += 1

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if name in {"classify", "extract", "repair", "classify_from_images", "extract_from_images"} and callable(attr):

            def wrapped(*args: Any, **kwargs: Any) -> Any:
                self._wait()
                return attr(*args, **kwargs)

            return wrapped
        return attr


def run(rpm: float, limit: int | None, mode: str = "image") -> list[dict[str, Any]]:
    items = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))[:limit]
    done_file = DATA / "results.jsonl"
    done: dict[str, dict[str, Any]] = {}
    if done_file.exists():
        for line in done_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                done[rec["id"]] = rec

    llm = ThrottledLLM(get_llm_provider(), rpm)
    with done_file.open("a", encoding="utf-8") as out:
        for n, item in enumerate(items, 1):
            if item["id"] in done:
                continue
            print(f"[{n}/{len(items)}] {item['id']}", flush=True)
            rec: dict[str, Any] = {"id": item["id"], "source": item["source"], "mode": mode}
            t0 = time.perf_counter()
            try:
                data = (DATA / item["relative_path"]).read_bytes()
                parsed = parse_document_bytes(
                    data, item["mime_type"], render_previews=False, use_ocr=True
                )
                images = render_page_images(data, item["mime_type"]) if mode == "image" else None
                res = extract_invoice_plain(parsed, llm=llm, images=images)
                got = res.payload.fields.model_dump()
                rec.update(
                    status=res.status,
                    doc_type=res.doc_type,
                    got={k: got.get(k) for k in SCORED_FIELDS},
                    checks=score_fields(got, item["labels"]),
                    errors=res.validation_errors,
                    confidences=res.confidences,
                    cost_usd=res.cost_usd,
                    model=res.model,
                    repair_attempts=res.repair_attempts,
                    read_mode=res.read_mode,
                    # Kept for the "text vs picture" analysis. The final answer is the picture read.
                    text_read=res.text_read,
                    disagreements=res.disagreements,
                )
            except Exception as exc:  # keep going; a crash is a result too
                rec.update(status="crashed", checks={}, error=f"{type(exc).__name__}: {exc}"[:300])
            rec["latency_s"] = round(time.perf_counter() - t0, 1)
            done[item["id"]] = rec
            out.write(json.dumps(rec) + "\n")
            out.flush()
    return [done[i["id"]] for i in items if i["id"] in done]


def _pct(a: int, b: int) -> str:
    return f"{a / b * 100:.1f}% ({a}/{b})" if b else "n/a"


def _text_vs_image_section(rows: list[dict[str, Any]], labels: dict[str, dict[str, Any]]) -> list[str]:
    """When the OCR-text read and the picture read disagree, which one was right?

    The final answer is always the picture read (a deliberate 'trust the picture for now' rule).
    This table checks that choice after the fact against the human labels.
    """
    lines = [
        "",
        "## Text read vs picture read (final answer = picture read)",
        "",
        f"Documents with both reads: **{len(rows)}**. A field is compared only where a label exists.",
        "",
        "| Field | Reads agree | Agree and right | Disagree: picture right | Disagree: text right | Disagree: both wrong |",
        "|---|---|---|---|---|---|",
    ]
    detail: list[str] = []
    for f in SCORED_FIELDS:
        agree = agree_ok = img_ok = txt_ok = both_bad = n = 0
        for r in rows:
            lab = labels.get(r["id"], {})
            if f not in r["checks"]:
                continue
            n += 1
            txt_fields = (r["text_read"] or {}).get("fields", {})
            txt_checks = score_fields(txt_fields, lab)
            t_ok = bool(txt_checks.get(f))
            i_ok = bool(r["checks"][f])
            if f not in (r.get("disagreements") or []):
                agree += 1
                agree_ok += i_ok
                continue
            if i_ok and not t_ok:
                img_ok += 1
            elif t_ok and not i_ok:
                txt_ok += 1
                detail.append(
                    f"- `{r['id']}` {f}: text read was right ({txt_fields.get(f)!r}), "
                    f"picture read was wrong ({r['got'].get(f)!r}); label {lab.get(f)!r}"
                )
            elif not t_ok and not i_ok:
                both_bad += 1
        if n:
            lines.append(f"| {f} | {agree}/{n} | {agree_ok}/{agree} | {img_ok} | {txt_ok} | {both_bad} |")
    if detail:
        lines += ["", "### Cases where keeping the picture read made the answer worse", ""] + detail
    dis = [r for r in rows if r.get("disagreements")]
    lines += ["", "### Every disagreement (for a manual look)", ""]
    if not dis:
        lines.append("- none")
    for r in dis:
        tf = (r["text_read"] or {}).get("fields", {})
        lines.append(
            f"- `{r['id']}` differ on {', '.join(r['disagreements'])}; "
            f"text read: {{{', '.join(f'{k}: {tf.get(k)!r}' for k in SCORED_FIELDS)}}}; "
            f"picture read: {r['got']}; label: {labels.get(r['id'])}"
        )
    return lines


def report(results: list[dict[str, Any]], labels: dict[str, dict[str, Any]]) -> str:
    scored = [r for r in results if r["status"] != "crashed"]
    by_src: dict[str, int] = {}
    for r in results:
        by_src[r["source"]] = by_src.get(r["source"], 0) + 1

    lines = [
        "# Real-data results (public documents)",
        "",
        f"- Documents: **{len(results)}** ({', '.join(f'{k}: {v}' for k, v in sorted(by_src.items()))})",
        f"- Reading mode: `{next((r.get('mode') for r in results if r.get('mode')), 'text')}`",
        f"- Model: `{next((r.get('model') for r in scored if r.get('model')), 'unknown')}`",
        "- Sources: CORD v2 (CC BY 4.0), SROIE 2019, RVL-CDIP invoices labelled by hand.",
        "- Small sample, so every percentage has a wide margin of error.",
        "",
        "## Field accuracy (only fields that have a label)",
        "",
        "| Field | Correct | Notes |",
        "|---|---|---|",
    ]
    notes = {
        "total": "all sources",
        "vendor": "SROIE and hand-labelled invoices (CORD has no store names)",
        "date": "SROIE and hand-labelled invoices (CORD has no dates)",
    }
    for f in SCORED_FIELDS:
        vals = [r["checks"][f] for r in scored if f in r["checks"]]
        if vals:
            lines.append(f"| {f} | {_pct(sum(vals), len(vals))} | {notes.get(f, '')} |")

    all_ok = {r["id"]: bool(r["checks"]) and all(r["checks"].values()) for r in scored}
    approved = [r for r in scored if r["status"] == "approved"]
    wrong_approved = [r for r in approved if not all_ok[r["id"]]]
    lines += [
        "",
        "## Routing (the number that matters in real use)",
        "",
        f"- Every labelled field right: {_pct(sum(all_ok.values()), len(scored))}",
        f"- Auto-approved: {_pct(len(approved), len(scored))}",
        f"- **Auto-approved but wrong: {_pct(len(wrong_approved), len(approved))}**",
        f"- Sent to review: {_pct(sum(r['status'] == 'needs_review' for r in scored), len(scored))}",
        f"- Crashed: {len(results) - len(scored)}",
    ]
    clean = [r for r in scored if not r["errors"]]
    if clean:
        lines += [
            "",
            "## Documents with no validation errors (does the confidence gate separate right from wrong?)",
            "",
            "| Document | Status | All fields right | Lowest confidence | Lowest field |",
            "|---|---|---|---|---|",
        ]
        for r in clean:
            conf = r.get("confidences") or {}
            low = min(conf, key=conf.get) if conf else "n/a"
            lines.append(
                f"| {r['id']} | {r['status']} | {'yes' if all_ok[r['id']] else 'NO'} | "
                f"{conf.get(low, float('nan')):.2f} | {low} |"
            )

    both = [r for r in scored if r.get("text_read")]
    if both:
        lines += _text_vs_image_section(both, labels)
    lat = sorted(r["latency_s"] for r in scored)
    if lat:
        lines += [
            "",
            "## Speed and cost",
            "",
            f"- Latency p50 {statistics.median(lat):.1f}s, p95 {lat[min(len(lat) - 1, int(len(lat) * 0.95))]:.1f}s "
            "(includes free-tier throttling, so it is not production latency)",
            f"- Total cost: ${sum(r.get('cost_usd', 0) for r in scored):.4f}",
        ]
    if wrong_approved:
        lines += ["", "## Approved but wrong (look at these first)", ""]
        for r in wrong_approved:
            bad = [k for k, v in r["checks"].items() if not v]
            lines.append(
                f"- `{r['id']}`: wrong {', '.join(bad)}; got {r['got']}, expected {labels[r['id']]}"
            )
    lines += [
        "",
        "## Limits",
        "",
        "- CORD receipts are Indonesian and carry no currency symbol, so the currency check sends many to review by design.",
        "- Thousands separators ('60.000') are a known trap; wrong totals there are real findings.",
        "- Single run, one model, small sample: treat as indicative, not as a benchmark.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpm", type=float, default=5.0)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument(
        "--mode",
        choices=["image", "text"],
        default="image",
        help="image: Gemini also sees the page picture (final answer = picture read); text: OCR text only",
    )
    a = ap.parse_args()
    results = run(a.rpm, a.limit, a.mode)
    labels = {i["id"]: i["labels"] for i in json.loads((DATA / "labels.json").read_text())}
    REPORT.write_text(report(results, labels), encoding="utf-8")
    print(f"Wrote {REPORT}")


if __name__ == "__main__":
    main()
