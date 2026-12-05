"""Compare retrieval term-coverage thresholds on the labeled consultancy corpus."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.core.config import get_settings
from app.retrieval.service import RetrievalService, query_term_coverage
from app.storage.database import SessionLocal
from app.storage.models import Document
from evaluation.datasets import select_evaluation_documents
from evaluation.metrics import evaluate_retrieval, evaluate_retrieval_acceptance
from evaluation.run_retrieval import load_dataset


def main(
    dataset_path: Path,
    source_namespace: str,
    thresholds: list[float],
    k: int,
    report_path: Path,
) -> dict:
    if k < 1:
        raise ValueError("k must be at least 1")
    if not thresholds or any(not 0 <= value <= 1 for value in thresholds):
        raise ValueError("Provide one or more term-coverage thresholds from 0 to 1")

    cases = load_dataset(dataset_path)
    settings = get_settings()
    retriever = RetrievalService()
    variants = []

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

        for threshold in thresholds:
            retriever.settings = SimpleNamespace(
                top_k=settings.top_k,
                similarity_threshold=settings.similarity_threshold,
                min_query_term_coverage=threshold,
                retrieval_candidate_multiplier=settings.retrieval_candidate_multiplier,
                embedding_dimensions=settings.embedding_dimensions,
            )
            retrieved_by_question = {}

            def retrieve(question: str):
                chunks = retriever.retrieve(
                    session, question, top_k=k, document_ids=document_ids
                )
                retrieved_by_question[question] = chunks
                return chunks

            result = evaluate_retrieval(cases, retrieve)
            result["acceptance"] = evaluate_retrieval_acceptance(
                result,
                k=k,
                required_k=settings.evaluation_recall_k,
                min_evidence_recall_at_k=settings.evaluation_min_evidence_recall_at_k,
                min_mrr=settings.evaluation_min_mrr,
                max_unsupported_retrieval_rate=settings.evaluation_max_unsupported_retrieval_rate,
            )

            case_by_id = {case["id"]: case for case in cases}
            category_summary = {}
            for category in sorted({case.get("category", "uncategorized") for case in cases}):
                category_rows = [
                    row
                    for row in result["case_results"]
                    if case_by_id[row["id"]].get("category", "uncategorized") == category
                ]
                answerable_rows = [row for row in category_rows if row["answerable"]]
                unsupported_rows = [row for row in category_rows if not row["answerable"]]
                category_summary[category] = {
                    "cases": len(category_rows),
                    "complete_evidence_hits": sum(
                        row["complete_evidence_hit_at_k"] for row in answerable_rows
                    ),
                    "answerable_cases": len(answerable_rows),
                    "unsupported_with_results": sum(
                        row["retrieved_count"] > 0 for row in unsupported_rows
                    ),
                    "unsupported_cases": len(unsupported_rows),
                }

            variants.append(
                {
                    "min_query_term_coverage": threshold,
                    "cases": result["cases"],
                    "answerable_cases": result["answerable_cases"],
                    "unsupported_cases": result["unsupported_cases"],
                    "evidence_recall_at_k": result["evidence_recall_at_k"],
                    "required_evidence_recall_at_k": result[
                        "required_evidence_recall_at_k"
                    ],
                    "mean_reciprocal_rank": result["mean_reciprocal_rank"],
                    "unsupported_retrieval_rate": result[
                        "unsupported_retrieval_rate"
                    ],
                    "acceptance": result["acceptance"],
                    "category_summary": category_summary,
                    "case_results": [
                        {
                            **row,
                            "retrieved_chunks": [
                                {
                                    "document_name": chunk.document_name,
                                    "score": chunk.score,
                                    "query_term_coverage": query_term_coverage(
                                        case_by_id[row["id"]]["question"], chunk.content
                                    ),
                                }
                                for chunk in retrieved_by_question[
                                    case_by_id[row["id"]]["question"]
                                ]
                            ],
                        }
                        for row in result["case_results"]
                    ],
                }
            )

    report = {
        "source_namespace": source_namespace,
        "indexed_document_count": len(documents),
        "k": k,
        "similarity_threshold": settings.similarity_threshold,
        "retrieval_candidate_multiplier": settings.retrieval_candidate_multiplier,
        "variants": variants,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Retrieval threshold comparison saved to {report_path}", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--source-namespace", default="synthetic-consultancy/v1")
    parser.add_argument("--thresholds", type=float, nargs="+", default=[0.6, 0.45, 0.3, 0.2])
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("evaluation/reports/consultancy-retrieval-threshold-comparison.json"),
    )
    args = parser.parse_args()
    main(args.dataset, args.source_namespace, args.thresholds, args.k, args.report)
