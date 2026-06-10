"""
GenAI Interview Task: Key Information Extractor

Candidate task:
This script uses an LLM to extract structured information from unstructured text.

Your task is to add suitable evaluation metrics where indicated.
For example, you may want to evaluate:
- valid JSON rate
- schema validity
- field-level accuracy
- partial credit / weighted field score
- missing value handling

This starter version intentionally does NOT include evaluation metrics.
"""

import os
import re
import json
from collections import Counter
from pathlib import Path

import pandas as pd
from groq import Groq


# ---------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------

MODEL_NAME = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
DATA_FILE = Path("data") / "Test_Data.csv"
RESULTS_DIR = Path("results")
RESULTS_DIR.mkdir(exist_ok=True)

# This is set to 1 by default to keep the task quick and cheap.
# Candidates may choose to increase this if they want to evaluate consistency.
CONSISTENCY_RUNS = int(os.getenv("CONSISTENCY_RUNS", "1"))

REQUIRED_FIELDS = ["person", "date", "action"]


# ---------------------------------------------------------------------
# Client setup
# ---------------------------------------------------------------------

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise ValueError(
        "GROQ_API_KEY is not set. Please set it as an environment variable before running this script."
    )

client = Groq(api_key=api_key)


# ---------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------

# Expected input file: data/Test_Data.csv
# Expected columns:
# - text
# - expected_person
# - expected_date
# - expected_action

df = pd.read_csv(DATA_FILE)


# ---------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------

def clean_json_output(output: str) -> str:
    """
    Cleans common LLM formatting issues.

    Even when asked for JSON only, models sometimes return markdown fences
    like ```json ... ```. This function removes those if present.
    """

    output = str(output).strip()
    output = re.sub(r"^```(?:json)?", "", output).strip()
    output = re.sub(r"```$", "", output).strip()
    return output


def parse_json_object(output: str) -> tuple[dict, bool]:
    """
    Attempts to parse a JSON object from an LLM output.

    Returns:
    - parsed object as a dictionary
    - True/False flag indicating whether parsing was successful
    """

    cleaned = clean_json_output(output)

    try:
        return json.loads(cleaned), True
    except json.JSONDecodeError:
        # Fallback: try to extract the first JSON-looking object
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)

        if match:
            try:
                return json.loads(match.group(0)), True
            except json.JSONDecodeError:
                pass

    return {}, False




# ---------------------------------------------------------------------
# Extraction function
# ---------------------------------------------------------------------

def extract_information(text: str) -> dict:
    """
    Asks the LLM to extract structured fields from text.

    The model is asked to return JSON. This is common in production GenAI
    pipelines because downstream systems often need structured outputs.
    """

    system_prompt = """
You are a precise information extraction assistant.

You extract structured information from short unstructured notes, updates,
messages, or meeting snippets.

Extract exactly these fields:
- person: the person responsible for the action, or the main person mentioned
- date: the date, deadline, time, or time period associated with the action
- action: the specific action, task, decision, or event described

Rules:
- Return ONLY valid JSON.
- Do not include markdown.
- Do not include any text before or after the JSON.
- Preserve the wording of dates/times as written where possible.
- Preserve enough detail in the action to make it useful.
- If a field is missing, return null.
- Do not infer information that is not present.
- If multiple people are mentioned, choose the person most directly responsible for the action.
- If multiple dates are mentioned, choose the date most directly linked to the action.
- Generate a confidence value between 0-1 to show any uncertainty about the extracted values
- Generate a rationale to justify the extracted valules, in the case of choosing between multiple options
  such as multiple names or dates, justify the chosen information.

Return this exact structure:
{
  "person": "...",
  "date": "...",
  "action": "..."
  "confidence": "...",
  "rationale": "..."
}
"""

    user_prompt = f"""
Text:
{text}
"""

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.0,
    )

    raw_output = response.choices[0].message.content.strip()
    parsed_output, valid_json = parse_json_object(raw_output)

    return {
        "raw_output": raw_output,
        "parsed_output": parsed_output,
        "valid_json": valid_json,
        "person": parsed_output.get("person"),
        "date": parsed_output.get("date"),
        "action": parsed_output.get("action"),
    }


# ---------------------------------------------------------------------
# Run pipeline
# ---------------------------------------------------------------------

rows = []

for _, row in df.iterrows():
    # Run once by default.
    # Candidates may choose to increase CONSISTENCY_RUNS to evaluate stability.
    runs = [extract_information(row["text"]) for _ in range(CONSISTENCY_RUNS)]

    primary_run = runs[0]

    people = [str(run.get("person")) for run in runs]

    print("\n---")
    print("TEXT:", row["text"])
    print("EXPECTED PERSON:", row["expected_person"])
    print("EXPECTED DATE:", row["expected_date"])
    print("EXPECTED ACTION:", row["expected_action"])
    print("RAW LLM OUTPUT:", primary_run["raw_output"])
    print("PARSED OUTPUT:", primary_run["parsed_output"])

    rows.append(
        {
            "raw_llm_output": primary_run["raw_output"],
            "parsed_output": json.dumps(primary_run["parsed_output"]),
            "valid_json": primary_run["valid_json"],
            "person": primary_run["person"],
            "date": primary_run["date"],
            "action": primary_run["action"],
        }
    )


df = pd.concat([df, pd.DataFrame(rows)], axis=1)


# ---------------------------------------------------------------------
# Save raw model outputs
# ---------------------------------------------------------------------

df.to_csv(RESULTS_DIR / "key_information_extractor_outputs.csv", index=False)


# ---------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------
# Evaluation logic lives in evaluation.py (metrics) and reporting.py (plots/tables)
# to keep this pipeline readable and the metrics independently testable.
#
# Metrics implemented (small, defensible set):
#   - Validity:   valid JSON rate, schema validity, missing-value handling
#   - Accuracy:   per-field accuracy at exact AND lenient (normalised+fuzzy) matching
#   - Aggregate:  exact-triple accuracy + weighted row score
#   - Diagnosis:  failure_type per row (invalid_json/schema_error/wrong_*/multi_actor/
#                 format_variance/none)
#   - Reliability: confidence calibration (accuracy by confidence bucket)

import evaluation as ev

df = ev.evaluate_dataframe(df)
summary = ev.summarize(df)

# Save per-row scores and the headline summary.
df.to_csv(RESULTS_DIR / "evaluation_detailed.csv", index=False)
with open(RESULTS_DIR / "evaluation_summary.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, default=str)

print("\n=== Evaluation summary ===")
print(json.dumps(summary, indent=2, default=str))

# Presentation assets (plots + tables). Optional: requires matplotlib.
try:
    import reporting as rp
    written = rp.generate_all(df, summary, RESULTS_DIR)
    print("\nPresentation assets:", ", ".join(written))
except ImportError:
    print("\n[reporting skipped] install matplotlib to generate plots/tables.")

print("\nPipeline complete.")
print("Outputs saved to results/")
