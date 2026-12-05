"""Evaluate vector retrieval directly, without calling an answer provider."""

import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.retrieval.service import RetrievalService
from app.storage.database import SessionLocal
from app.storage.models import Document
from evaluation.datasets import select_evaluation_documents
from evaluation.metrics import evaluate_retrieval, evaluate_retrieval_acceptance


def load_dataset(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as dataset_file:
        cases = [
            json.loads(line)
            for line in dataset_file
            if line.strip() and not line.lstrip().startswith("#")
        ]
    if not cases:
        raise SystemExit("Evaluation dataset is empty")
    seen_ids = set()
    for case in cases:
        if not isinstance(case, dict):
            raise TypeError("Each evaluation case must be a JSON object")
        if not {"id", "question", "answerable"}.issubset(case):
            raise ValueError("Each evaluation case requires id, question, and answerable fields")
        if not isinstance(case["id"], str) or not case["id"].strip():
            raise ValueError("Evaluation case IDs must be non-empty strings")
        if case["id"] in seen_ids:
            raise ValueError(f"Duplicate evaluation case ID: {case['id']}")
        seen_ids.add(case["id"])
        if not isinstance(case["question"], str) or not case["question"].strip():
            raise ValueError(f"Evaluation case '{case['id']}' has an empty question")
        if not isinstance(case["answerable"], bool):
            raise TypeError(f"Evaluation case '{case['id']}' must set answerable to a boolean")
        if case["answerable"]:
            evidence = case.get("expected_evidence")
            if isinstance(evidence, str):
                has_evidence = bool(evidence.strip())
            elif isinstance(evidence, list):
                has_evidence = bool(evidence) and all(
                    isinstance(item, dict)
                    and isinstance(item.get("source"), str)
                    and bool(item["source"].strip())
                    and isinstance(item.get("quote"), str)
                    and bool(item["quote"].strip())
                    for item in evidence
                )
            else:
                has_evidence = False
            if not has_evidence:
                raise ValueError(f"Answerable case '{case['id']}' needs expected_evidence")
            sources = {
                item.get("source") for item in evidence
            } if isinstance(evidence, list) else set()
            source = case.get("relevant_document")
            if not (sources or (isinstance(source, str) and source.strip())):
                raise ValueError(
                    f"Answerable case '{case['id']}' needs a relevant_document or source-labeled evidence"
                )
    return cases


def main(
    dataset_path: Path,
    k: int = 5,
    report_path: Path | None = None,
    source_namespace: str | None = None,
) -> dict:
    if k < 1:
        raise ValueError("k must be at least 1")
    cases = load_dataset(dataset_path)
    retriever = RetrievalService()
    with SessionLocal() as session:
        all_documents = [
            {
                "id": document.id,
                "filename": document.filename,
                "source_uri": document.source_uri,
                "status": document.status,
            }
            for document in session.scalars(select(Document)).all()
        ]
        documents = select_evaluation_documents(all_documents, cases, source_namespace)
        document_ids = [document["id"] for document in documents]
        report = evaluate_retrieval(
            cases,
            lambda question: retriever.retrieve(
                session, question, top_k=k, document_ids=document_ids
            ),
        )
    report["k"] = k
    report["source_namespace"] = source_namespace
    report["indexed_document_count"] = len(documents)
    settings = get_settings()
    report["retrieval_configuration"] = {
        "similarity_threshold": settings.similarity_threshold,
        "full_query_term_coverage": settings.min_query_term_coverage,
        "clause_query_term_coverage": min(settings.min_query_term_coverage, 0.3),
        "candidate_multiplier": settings.retrieval_candidate_multiplier,
        "query_expansion": "full query plus meaningful clauses with reciprocal-rank fusion",
    }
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
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--source-namespace",
        help="Restrict retrieval to every indexed document whose source URI has this prefix",
    )
    args = parser.parse_args()
    main(args.dataset, args.k, args.report, args.source_namespace)
