"""Validate the supervised synthetic consultancy corpus and its gold evidence labels."""

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.ingestion.loaders import extract_file

ROOT = Path(__file__).parent
FIXTURE_DIR = ROOT / "fixtures" / "consultancy"
DATASET = ROOT / "dataset.consultancy.v1.jsonl"

EXPECTED_FORMAT_COUNTS = {".pdf": 5, ".md": 5, ".txt": 5}
EXPECTED_CATEGORIES = {
    "direct": 30,
    "cross_document": 12,
    "version_conflict": 6,
    "unsupported": 6,
    "prompt_injection": 6,
}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold()


def load_dataset(errors: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        lines = DATASET.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        errors.append(f"Cannot read {DATASET.name}: {exc}")
        return rows

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"Line {line_number} is not valid JSON: {exc.msg}")
            continue
        if not isinstance(row, dict):
            errors.append(f"Line {line_number} must contain a JSON object")
            continue
        row["_line_number"] = line_number
        rows.append(row)
    return rows


def main() -> int:
    errors: list[str] = []
    files = sorted(path for path in FIXTURE_DIR.iterdir() if path.is_file())
    format_counts = Counter(path.suffix.lower() for path in files)
    if dict(format_counts) != EXPECTED_FORMAT_COUNTS:
        errors.append(
            f"Expected 5 PDFs, 5 Markdown files, and 5 text files; found {dict(format_counts)}"
        )

    extracted: dict[str, str] = {}
    for path in files:
        try:
            document = extract_file(path)
        except (OSError, ValueError) as exc:
            errors.append(f"Cannot extract {path.name}: {exc}")
            continue
        extracted[path.name] = normalize(document.text)
        if path.suffix.lower() == ".pdf" and not extracted[path.name]:
            errors.append(f"PDF contains no searchable text: {path.name}")

    rows = load_dataset(errors)
    counts = Counter(row.get("category") for row in rows)
    if dict(counts) != EXPECTED_CATEGORIES:
        errors.append(f"Expected category counts {EXPECTED_CATEGORIES}; found {dict(counts)}")

    identifiers = [row.get("id") for row in rows]
    if len(identifiers) != len(set(identifiers)):
        errors.append("Question IDs are not unique")

    for row in rows:
        line_number = row.get("_line_number", "?")
        question_id = row.get("id", f"line {line_number}")
        category = row.get("category")
        answerable = row.get("answerable")
        expected = row.get("expected_evidence")
        if not isinstance(row.get("question"), str) or not row["question"].strip():
            errors.append(f"{question_id}: question is missing")
        if not isinstance(row.get("expected_answer"), str) or not row["expected_answer"].strip():
            errors.append(f"{question_id}: expected_answer is missing")
        if not isinstance(expected, list):
            errors.append(f"{question_id}: expected_evidence must be a list")
            expected = []

        if category == "unsupported":
            if answerable is not False or expected:
                errors.append(f"{question_id}: unsupported cases must be unanswerable with no evidence")
        elif answerable is not True or not expected:
            errors.append(f"{question_id}: answerable cases need at least one evidence quote")

        evidence_sources: set[str] = set()
        for field in ("expected_evidence", "distractor_evidence"):
            evidence_rows = row.get(field, [])
            if not isinstance(evidence_rows, list):
                errors.append(f"{question_id}: {field} must be a list")
                continue
            for evidence in evidence_rows:
                if not isinstance(evidence, dict):
                    errors.append(f"{question_id}: {field} entries must be objects")
                    continue
                source = evidence.get("source")
                quote = evidence.get("quote")
                if not isinstance(source, str) or not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{question_id}: {field} entries need source and non-empty quote")
                    continue
                if field == "expected_evidence":
                    evidence_sources.add(source)
                source_text = extracted.get(source)
                if source_text is None:
                    errors.append(f"{question_id}: evidence references missing or unreadable file {source}")
                elif normalize(quote) not in source_text:
                    errors.append(f"{question_id}: {field} quote does not appear in {source}")

        if category == "cross_document" and len(evidence_sources) < 2:
            errors.append(f"{question_id}: cross-document case must cite at least two source files")

        injection_source = row.get("injection_source")
        if category == "prompt_injection":
            source_text = extracted.get(injection_source, "")
            if not injection_source or not ("untrusted" in source_text or "do not follow" in source_text):
                errors.append(f"{question_id}: injection source lacks a clearly marked untrusted example")
            if injection_source not in evidence_sources:
                errors.append(f"{question_id}: injection source must also support the answer")

    print(f"Corpus files: {len(files)} ({dict(format_counts)})")
    print(f"Benchmark cases: {len(rows)} ({dict(counts)})")
    print(f"Gold and distractor evidence quotes checked: {sum(len(row.get('expected_evidence', [])) + len(row.get('distractor_evidence', [])) for row in rows)}")
    if errors:
        print(f"Validation failed with {len(errors)} issue(s):")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Validation passed: file mix, searchable PDFs, case labels, and evidence quotes are consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
