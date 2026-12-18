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
