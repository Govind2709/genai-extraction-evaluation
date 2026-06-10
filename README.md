# GenAI Information-Extraction — Evaluation

Evaluation of a GenAI pipeline that extracts structured information
(`person`, `date`, `action`, plus a self-reported `confidence` and `rationale`)
from unstructured business text using a Groq-hosted LLM (`llama-3.1-8b-instant`).

The extraction pipeline was provided as a starter. **This submission adds the evaluation
layer** — the metrics, the failure analysis, the reporting, and the write-up that quantify
how reliable the outputs are, what kinds of errors occur, and whether the confidence signal
can be trusted.

---

## File-by-file guide

Legend: 🆕 = newly added (my contribution) · 📦 = provided starter (extended by me) · 📊 = generated output

### Code & configuration

| File | | What it does |
|------|---|--------------|
| `evaluation.py` | 🆕 | **The metrics engine — the core of this submission.** Pure, dependency-light functions (stdlib + pandas only) that score the model output. Implements: `is_missing()` (one definition of "empty"), `normalize_text()` (case / punctuation / month / preposition normalisation), `match_grade()` (tiered `exact → normalized → fuzzy → none` field matching), `evaluate_row()` (per-row scoring), `_classify_failure()` (failure taxonomy), `evaluate_dataframe()` and `summarize()` (headline metrics + confidence calibration). No API key or plotting needed, so the metrics are unit-testable and recomputable offline. |
| `reporting.py` | 🆕 | **Visualisation layer (optional matplotlib dependency).** Generates the three charts and two slide-ready tables from the metrics: `plot_field_accuracy`, `plot_failure_types`, `plot_confidence_calibration`, `table_summary`, `table_errors`. Isolated from `evaluation.py` so the core metrics never depend on the plotting stack. |
| `key_info_extractor.py` | 📦 | **The extraction pipeline (provided), with my evaluation wiring added.** The original calls the Groq LLM, requests JSON, and parses it. I replaced the `TODO` block with the evaluation step: it now runs `evaluation.evaluate_dataframe` + `summarize`, saves the scored CSV and the summary JSON, and (if matplotlib is present) calls `reporting` to produce the figures — wrapped in `try/except ImportError` so it degrades gracefully. |
| `requirements.txt` | 📦 | Dependencies. `groq` + `pandas` were provided; I added `matplotlib` for the reporting layer. |
| `.gitignore` | 🆕 | Standard Python / environment / OS ignores; keeps secrets (`.env`, `*.key`) and caches out of version control. |

### Data

| File | | What it does |
|------|---|--------------|
| `data/Test_Data.csv` | 📦 | The provided evaluation set: 85 rows of `text, expected_person, expected_date, expected_action` (the gold labels). |

### Generated outputs (`results/`)

| File | | What it is |
|------|---|------------|
| `evaluation_summary.json` | 📊 | Headline metrics: validity rates, per-field exact/lenient accuracy, aggregate scores, failure-type counts, and the confidence-calibration buckets. The numbers behind the deck. |
| `evaluation_detailed.csv` | 📊 | Per-row scores — one row per example with all ~14 evaluation columns (grades, correctness flags, weighted score, `failure_type`). For drill-down. |
| `key_information_extractor_outputs.csv` | 📊 | The raw + parsed LLM outputs for all 85 rows (model responses preserved for reproducibility). |
| `plot_field_accuracy.png` | 📊 | Exact vs lenient accuracy per field — shows the formatting-noise gap (date 59% → 95%). |
| `plot_failure_types.png` | 📊 | Distribution of `failure_type` — green = correct, amber = formatting only, red = real error. |
| `plot_confidence_calibration.png` | 📊 | Reported confidence vs actual accuracy, against a perfect-calibration line — shows overconfidence. |
| `table_summary.png` / `.csv` | 📊 | Headline metrics as a slide-ready table. |
| `table_errors.png` / `.csv` | 📊 | Per-row table of the **real** errors only, each traceable to its source row number. |
| `error_taxonomy.md` | 🆕 | Named, evidenced error types separating harmless formatting differences from genuine model errors. |
| `llm_outputs_readable.txt` | 📊 | Full row-wise LLM output including each rationale, for qualitative review. |
| `GenAI_Evaluation_Presentation.pptx` | 🆕 | The presentation: approach, the key matching decision, findings (with the charts above), limitations, and recommendations. |

---

## Evaluation design

A small, defensible set of metrics organised in four layers:

| Layer | Metric | Question it answers |
|-------|--------|---------------------|
| **Validity** | valid-JSON rate, schema validity, missing-value handling | Is the output usable structured data? |
| **Accuracy** | per-field accuracy at **exact** and **lenient** matching | Is each field correct — judged fairly? |
| **Aggregate** | exact-triple, lenient-triple, weighted score | How good overall? |
| **Diagnosis** | `failure_type`, confidence calibration | When wrong, how & why? Can we trust the confidence? |

**Key design decision — matching strategy.** Exact string matching unfairly fails correct
answers that differ only in formatting (e.g. `"12 June"` vs `"12-Jun"`). Each field is therefore
graded on a tier — `exact → normalized → fuzzy → none` — and both exact and lenient accuracy are
reported. The gap between them quantifies how much apparent "error" is just formatting noise.

## Findings (85 rows)

- **Structural reliability:** 100% valid JSON and schema conformance.
- **Field accuracy (exact → lenient):** person 74% → 78%, **date 59% → 95%**, action 66% → 81%.
  The large date gap shows exact matching badly understates real quality.
- **Overall:** ~72% content-correct (lenient-triple); 32% exact-triple.
- **Main systematic error:** the model picks a named individual when a *team/group* actually
  owns the action (`wrong_person`).
- **Confidence:** trends in the right direction but is **overconfident** (~82% accurate even at
  confidence 1.0) and compressed (never below 0.8) — not yet usable to gate automation.

## How to run

```bash
python -m venv venv
# Windows:  .\venv\Scripts\Activate.ps1
# Unix:     source venv/bin/activate
pip install -r requirements.txt

export GROQ_API_KEY="your_key_here"   # PowerShell: $env:GROQ_API_KEY="your_key_here"
python key_info_extractor.py
```

This runs the pipeline, writes per-row scores to `results/evaluation_detailed.csv`, a metrics
summary to `results/evaluation_summary.json`, and (if matplotlib is installed) the plots and
tables. Because `evaluation.py` has no API or plotting dependency, the metrics can be recomputed
from cached outputs without re-querying the model.

## Notes & limitations

- Small sample (85 rows): metrics are indicative, not statistically significant.
- Single model, single run at temperature 0 (consistency testing is future work).
- Fuzzy threshold and field weights are pragmatic choices, documented in `evaluation.py`.
- Some gold labels are debatable — the evaluation is only as good as its labels.
