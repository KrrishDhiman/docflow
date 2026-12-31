# Datasets

Synthetic data (`evals/generate_dataset.py`) is easy and says little about real documents.
The real-data check uses public datasets only, built by `evals/prepare_real.py`
and run by `evals/real_eval.py` (results in `docs/REAL_RESULTS.md`).

| Source | Used for | Licence / terms |
|---|---|---|
| CORD v2 (Naver Clova) | receipt totals | CC BY 4.0, https://github.com/clovaai/cord |
| SROIE 2019 (ICDAR) | company, date, total | check the terms of the copy you download |
| RVL-CDIP invoices | invoices, labelled by hand | IIT-CDIP / Legacy Tobacco Documents Library terms |

Images are not committed (`evals/data/real_50/` is git-ignored). Credit these sources in the README.
Free Gemini tier note: Google may train on free-tier inputs, so only public datasets go through it,
never private bills.

## Fresh set (the honest score)

The first 47 documents (`real_50`) were used to find and fix problems, so scores on them are
too good. `real_fresh` is built from documents none of those changes were made on:

```
python evals/export_sroie_hf.py --out PATH/TO/sroie_more --skip 35 --n 140
python evals/prepare_real.py --out real_fresh --seed 7 --exclude evals/data/real_50/labels.json --cord 20 --sroie-dir PATH/TO/sroie_more --sroie 100
python evals/real_eval.py --rpm 5 --data real_fresh
```

The first 47 used the first 35 rows of the Hugging Face SROIE `test` split (`jsdnrs/ICDAR2019-SROIE`, CC BY 4.0).
`--skip 35` starts after them, and `prepare_real.py` also drops any receipt whose company, date and total
match one already used (the same receipt scanned twice).

Rules: run it once with the code frozen. Half of each source is marked `calibrate` (any cutoff
may be chosen on it) and half `test` (only used to check). The report shows 95% ranges, because
a small sample cannot give an exact percentage. If code is changed after seeing these results,
the fresh set is used up and a new one (new `--seed`) is needed.
