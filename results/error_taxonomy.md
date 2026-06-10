# LLM Extraction — Error Taxonomy

Model: `llama-3.1-8b-instant` (Groq) · Temperature 0 · 85 rows · all returned valid JSON.

This taxonomy separates **true model errors** from **harmless formatting differences** — the
central reason exact-string matching alone would misrepresent performance. Each type is named,
explained, and backed by real row examples for the presentation.

---

## E0 — Format Variance (NOT a real error)
The value is semantically correct but written differently from the gold label. Penalised by
exact match, should pass under normalised/fuzzy matching.

- **Date reordering** — Row 2: `Friday, 3pm` vs expected `3pm on Friday`; Row 11: `tomorrow 10am` vs `10am tomorrow`.
- **Preposition retained** — Row 3: `by 5 May` vs `05-May`; Row 18: `by 30 September` vs `30-Sep`; Row 13: `by the end of the day` vs `end of the day`; Row 38: `before Thursday afternoon` vs `Thursday afternoon`.
- **Date notation** — Row 80: `9 am` vs `9:00 AM`; Row 1: `12 June` vs `12-Jun`.
- **Casing / wording** — `James` vs `james`; `send the revised prompts` vs `Send Revised Prompts`.

**Takeaway:** ~5–8 "failures" under strict matching are not failures. Report strict AND
normalised accuracy so the gap is visible.

---

## E1 — Actor Attribution Error (TRUE error — most common & most systematic)
Model selects the wrong responsible party. **16 person mismatches**, dominated by one bias:

### E1a — Group-vs-Individual bias (the headline finding)
When a sentence names an **individual** but a **team/group** actually owns the action, the model
grabs the salient named human instead of the group.

| Row | Text (abridged) | Expected | Got |
|-----|-----------------|----------|-----|
| 59 | "James raised concerns… **The data engineering team** will provide…" | Data engineering team | James |
| 62 | "Daniel attended… **The governance team** will publish…" | Governance team | Daniel |
| 63 | "The client met with Rachel… **The client** will confirm…" | Client | Rachel |
| 72 | "James spoke with the vendor… **The vendor** committed…" | Vendor | James |
| 73 | "Sarah reviewed… with the architecture team. **The architecture team** will document…" | Architecture team | Sarah |
| 75 | "Marcus discussed… with Priya. **Support teams** will complete…" | Support teams | Marcus |

Also rows 60, 64, 66, 67, 68, 69, 70 (same pattern: Client / Leadership / QA team / Steering
committee / Analytics team expected, individual returned).

### E1b — Clause attribution error
Multi-clause sentence; model locks onto the first clause's actor instead of the action's actor.
- **Row 85**: "Sarah will review… **James will submit the final version on Friday**." → expected James/Friday/submit, got Sarah/tomorrow/review (whole triple wrong).

**Root cause:** salience/recency bias toward named individuals; weak tracking of which subject
the *action verb* actually attaches to.

---

## E2 — Multi-Actor / Over-Extraction (TRUE error)
Returns multiple names where a single actor is expected.
- Row 65: `James and Sophie` (expected Infrastructure team)
- Row 71: `Emma and Natalie` (expected Client)
- Row 77: `Ben and Oliver` (expected Client)
- Row 30: `Tom or Priya` — *matches* gold here (genuinely ambiguous), but the `or` form is fragile downstream.

Breaks the "single responsible person" contract and any system consuming one value.

---

## E3 — Action Degradation (TRUE error)
Action field loses the underlying task meaning.
- **Row 80**: action = `step in` instead of `present the findings`. Model captured the
  surface verb of the second clause, not the task being handed over.

---

## E4 — Missing-Value Representation Inconsistency (data-contract error)
"Missing" is encoded inconsistently, breaking downstream parsing.
- Row 10: date returned as the **literal string `"null"`** instead of JSON `null`.
- Elsewhere missing person comes back as empty string / blank.
- Prompt says "return null" but model is inconsistent about null vs "null" vs "".

---

## E5 — Confidence Miscalibration / Overconfidence (reliability error)
Self-reported confidence does not track correctness.
- Distribution is compressed: almost all rows are `1` or `0.9`; lowest seen is `0.8`.
- **Row 80** (action wrong) still reports `0.8`; **Row 73** (wrong actor) reports `0.9`;
  **Row 85** (entire triple wrong) reports `0.9`.

**Takeaway:** the `confidence` field cannot be used as-is for routing/auto-accept thresholds.

---

## Summary for the deck
| Type | Name | Real error? | Count (approx) | Why it matters |
|------|------|-------------|----------------|----------------|
| E0 | Format variance | No | ~8 | Inflates apparent error; needs normalised matching |
| E1 | Actor attribution (group-vs-individual) | **Yes** | ~14 | Systematic, explainable, fixable via prompt |
| E2 | Multi-actor over-extraction | Yes | 3 | Breaks single-value contract |
| E3 | Action degradation | Yes | 1+ | Output unusable for that task |
| E4 | Missing-value inconsistency | Yes | 1+ | Breaks downstream parsing |
| E5 | Confidence miscalibration | Yes | many | Confidence not trustworthy for automation |

**One-line story:** The model nails simple single-actor sentences but has a systematic
**group-vs-individual attribution bias** on multi-entity business text, and its confidence
scores don't flag when it's wrong — so evaluation must use normalised matching (to avoid
penalising E0) and report E1/E5 as the real risks.
