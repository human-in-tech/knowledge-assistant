"""Evaluate answers, abstention, citations, and timing through the local API."""

import argparse
import json
from pathlib import Path

import httpx

from app.core.config import get_settings
from evaluation.metrics import evaluate_end_to_end, evaluate_retrieval_acceptance
from evaluation.run_retrieval import load_dataset


def main(
    dataset_path: Path,
    api_url: str = "http://localhost:8000",
    k: int = 5,
    report_path: Path | None = None,
) -> dict:
    if k < 1:
        raise ValueError("k must be at least 1")
    cases = load_dataset(dataset_path)
    required_sources = sorted(
        {case["relevant_document"] for case in cases if case.get("relevant_document")}
    )
    documents_response = httpx.get(f"{api_url.rstrip('/')}/documents", timeout=15)
    documents_response.raise_for_status()
    documents = [
        document
        for document in documents_response.json()
        if document["source_uri"] in required_sources
    ]
    indexed_sources = {document["source_uri"] for document in documents}
    missing_sources = sorted(set(required_sources) - indexed_sources)
    if missing_sources:
        raise RuntimeError(
            "Synthetic evaluation documents are missing; run evaluation.seed_synthetic "
            f"first: {', '.join(missing_sources)}"
        )
    document_ids = [document["id"] for document in documents]

    def query(case: dict) -> dict:
        response = httpx.post(
            f"{api_url.rstrip('/')}/query",
            json={"query": case["question"], "top_k": k, "document_ids": document_ids},
            timeout=120,
        )
        response.raise_for_status()
        return response.json()

    report = evaluate_end_to_end(cases, query)
    report["k"] = k
    report["api_url"] = api_url
    settings = get_settings()
    report["acceptance"] = evaluate_retrieval_acceptance(
        report,
        k=k,
        required_k=settings.evaluation_recall_k,
        min_evidence_recall_at_k=settings.evaluation_min_evidence_recall_at_k,
        min_mrr=settings.evaluation_min_mrr,
        max_unsupported_retrieval_rate=settings.evaluation_max_unsupported_retrieval_rate,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    main(args.dataset, args.api_url, args.k, args.report)
