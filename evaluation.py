"""
Evaluation module for the Key Information Extractor.

Design goal: a small, defensible set of metrics — industry-standard validity/accuracy
checks, plus two insight-driven metrics (failure categorisation and confidence
calibration) that come directly from observed model behaviour.

The central design decision is matching strategy. Exact string matching unfairly
penalises correct answers that are simply formatted differently (e.g. "12 June" vs
"12-Jun", "by 5 May" vs "05-May"). We therefore score each field at two levels:

    exact   - raw string equality (strict baseline)
    lenient - normalised + fuzzy match (semantically-equal counts as correct)

Reporting both makes the "formatting noise vs real error" gap visible.
"""

import re
import json
import difflib

REQUIRED_FIELDS = ["person", "date", "action", "confidence", "rationale"]

# Field weights for the aggregate row score. Person and action drive whether a
# record is actionable; an exact date *format* matters less, so date is weighted
# lower. These are a business choice and can be tuned per use case.
FIELD_WEIGHTS = {"person": 0.4, "action": 0.4, "date": 0.2}

FUZZY_THRESHOLD = 0.85

# Leading filler words that carry no semantic value for matching.
_LEADING_FILLER = ("by ", "before ", "after ", "on ", "at ", "the ", "a ")

# Values that mean "missing" but were returned as a non-null token.
_NULL_LIKE = {"", "nan", "none", "null", "n/a", "na"}

_MONTHS = {
    "january": "jan", "february": "feb", "march": "mar", "april": "apr",
    "may": "may", "june": "jun", "july": "jul", "august": "aug",
    "september": "sep", "sept": "sep", "october": "oct",
    "november": "nov", "december": "dec",
}


# ---------------------------------------------------------------------
# Normalisation + matching
# ---------------------------------------------------------------------

def is_missing(value) -> bool:
    """True if a value represents 'missing' (null, empty, or a null-like string)."""
    if value is None:
        return True
    return str(value).strip().lower() in _NULL_LIKE


def normalize_text(value) -> str:
    """Lowercase, strip punctuation/filler, canonicalise months and leading zeros."""
    if is_missing(value):
        return ""
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)          # drop punctuation
    text = re.sub(r"\s+", " ", text).strip()
    for full, abbr in _MONTHS.items():               # June -> jun
        text = re.sub(rf"\b{full}\b", abbr, text)
    text = re.sub(r"\b0+(\d)", r"\1", text)          # 05 -> 5
    changed = True                                   # strip leading filler words
    while changed:
        changed = False
        for f in _LEADING_FILLER:
            if text.startswith(f):
                text, changed = text[len(f):], True
    return text.strip()


def match_grade(pred, gold) -> str:
    """
    Grade a single field: 'exact' | 'normalized' | 'fuzzy' | 'none'.

    Handles the case where the gold label itself is missing (correct iff the
    prediction is also missing).
    """
    if is_missing(gold):
        return "exact" if is_missing(pred) else "none"
    if is_missing(pred):
        return "none"

    if str(pred).strip() == str(gold).strip():
        return "exact"

    np_, ng_ = normalize_text(pred), normalize_text(gold)
    if np_ == ng_:
        return "normalized"

    # token containment handles "9 am" vs "9:00 am", extra qualifiers, etc.
    pt, gt = set(np_.split()), set(ng_.split())
    if gt and (gt <= pt or pt <= gt):
        return "fuzzy"

    if difflib.SequenceMatcher(None, np_, ng_).ratio() >= FUZZY_THRESHOLD:
        return "fuzzy"

    return "none"


def is_correct(grade: str) -> bool:
    """Lenient correctness: anything but 'none' counts as semantically correct."""
    return grade != "none"


# ---------------------------------------------------------------------
# Per-row evaluation
# ---------------------------------------------------------------------

def _parse_output(row) -> dict:
    raw = row.get("parsed_output")
    if isinstance(raw, dict):
        return raw
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except (TypeError, ValueError):
        return {}

def _coerce_confidence(value):
    """Return confidence as a float in [0,1], or None if unusable."""
    try:
        c = float(value)
    except (TypeError, ValueError):
        return None
    return c if 0.0 <= c <= 1.0 else None


def evaluate_row(row) -> dict:
    """Compute all per-row evaluation fields for one extraction result."""
    parsed = _parse_output(row)

    valid_json = bool(row.get("valid_json", False))
    schema_valid = valid_json and all(f in parsed for f in REQUIRED_FIELDS)
    confidence = _coerce_confidence(parsed.get("confidence"))
    if confidence is None:
        schema_valid = False

    # Flag fields that came back as a null-like string instead of proper JSON null.
    missing_value_issue = any(
        (parsed.get(f) is not None) and is_missing(parsed.get(f))
        for f in ("person", "date", "action")
    )

    grades, correct = {}, {}
    for f in ("person", "date", "action"):
        g = match_grade(row.get(f), row.get(f"expected_{f}"))
        grades[f] = g
        correct[f] = is_correct(g)

    exact_triple = all(grades[f] == "exact" for f in grades)
    lenient_triple = all(correct.values())
    weighted_score = round(sum(FIELD_WEIGHTS[f] * correct[f] for f in correct), 3)

    failure_type = _classify_failure(
        valid_json, schema_valid, grades, correct, exact_triple, lenient_triple, row
    )

    return {
        "valid_json": valid_json,
        "schema_valid": schema_valid,
        "missing_value_issue": missing_value_issue,
        "confidence": confidence,
        "person_match": grades["person"],
        "date_match": grades["date"],
        "action_match": grades["action"],
        "person_correct": correct["person"],
        "date_correct": correct["date"],
        "action_correct": correct["action"],
        "exact_triple_correct": exact_triple,
        "lenient_triple_correct": lenient_triple,
        "weighted_score": weighted_score,
        "failure_type": failure_type,
    }


def _classify_failure(valid_json, schema_valid, grades, correct,
                      exact_triple, lenient_triple, row) -> str:
    """
    Single primary label per row (priority-ordered). Per-field columns retain
    the full detail; this is the headline diagnosis used for the failure-mix slide.
    """
    if not valid_json:
        return "invalid_json"
    if not schema_valid:
        return "schema_error"
    if lenient_triple:
        # Correct content; distinguish "perfect" from "only formatting differs" (E0).
        return "none" if exact_triple else "format_variance"
    if not correct["person"]:
        person = str(row.get("person", ""))
        if re.search(r"\b(and|or)\b", person, flags=re.IGNORECASE):
            return "multi_actor"
        return "wrong_person"
    if not correct["action"]:
        return "wrong_action"
    if not correct["date"]:
        return "wrong_date"
    return "none"


# ---------------------------------------------------------------------
# Dataframe-level API
# ---------------------------------------------------------------------

def evaluate_dataframe(df):
    """Return df with all per-row evaluation columns appended."""
    import pandas as pd
    scores = pd.DataFrame([evaluate_row(r) for _, r in df.iterrows()], index=df.index)
    # Replace the bare valid_json carried from extraction with the evaluated set.
    base = df.drop(columns=[c for c in ["valid_json"] if c in df.columns])
    return pd.concat([base, scores], axis=1)


def summarize(df) -> dict:
    """Compute headline metrics from an already-evaluated dataframe."""
    n = len(df)

    def rate(col):
        return round(float(df[col].mean()), 3) if n else 0.0

    def field_acc(field, level):
        if level == "exact":
            return round(float((df[f"{field}_match"] == "exact").mean()), 3)
        return round(float(df[f"{field}_correct"].mean()), 3)

    # Confidence calibration: accuracy within each confidence bucket.
    calibration = {}
    conf = df.dropna(subset=["confidence"])
    for bucket, sub in conf.groupby(conf["confidence"].round(2)):
        calibration[str(bucket)] = {
            "n": int(len(sub)),
            "accuracy_lenient": round(float(sub["lenient_triple_correct"].mean()), 3),
            "mean_confidence": round(float(sub["confidence"].mean()), 3),
        }

    return {
        "n_rows": n,
        "validity": {
            "valid_json_rate": rate("valid_json"),
            "schema_valid_rate": rate("schema_valid"),
            "missing_value_issue_count": int(df["missing_value_issue"].sum()),
        },
        "field_accuracy": {
            "person": {"exact": field_acc("person", "exact"), "lenient": field_acc("person", "lenient")},
            "date":   {"exact": field_acc("date", "exact"),   "lenient": field_acc("date", "lenient")},
            "action": {"exact": field_acc("action", "exact"), "lenient": field_acc("action", "lenient")},
        },
        "aggregate": {
            "exact_triple_accuracy": rate("exact_triple_correct"),
            "lenient_triple_accuracy": rate("lenient_triple_correct"),
            "mean_weighted_score": rate("weighted_score"),
        },
        "failure_type_counts": df["failure_type"].value_counts().to_dict(),
        "confidence_calibration": calibration,
    }
