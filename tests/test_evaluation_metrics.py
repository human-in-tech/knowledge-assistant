from pathlib import Path

from evaluation.metrics import (
    evaluate_end_to_end,
    evaluate_retrieval,
    evaluate_retrieval_acceptance,
)
from evaluation.run_retrieval import load_dataset


class SimpleChunk:
    def __init__(self, content):
        self.content = content


def test_synthetic_dataset_has_answerable_and_unsupported_cases():
    dataset = Path("evaluation/dataset.example.jsonl")

    cases = load_dataset(dataset)

    assert len(cases) == 8
    assert sum(case["answerable"] for case in cases) == 6
    assert sum(not case["answerable"] for case in cases) == 2


def test_retrieval_metrics_match_expected_evidence_and_unsupported_cases():
    cases = [
        {
            "id": "hit",
            "question": "capacity?",
            "expected_evidence": "holds 1.2 liters",
            "answerable": True,
        },
        {
            "id": "rank-two",
            "question": "warranty?",
            "expected_evidence": "warranty lasts 18 months",
            "answerable": True,
        },
        {
            "id": "miss",
            "question": "material?",
            "expected_evidence": "made of copper",
            "answerable": True,
        },
        {
            "id": "unsupported",
            "question": "CEO?",
            "expected_evidence": None,
            "answerable": False,
        },
    ]
    answers = {
        "capacity?": [SimpleChunk("The K-14 holds 1.2 liters.")],
        "warranty?": [SimpleChunk("Other text."), SimpleChunk("The warranty lasts 18 months.")],
        "material?": [SimpleChunk("The product is blue.")],
        "CEO?": [SimpleChunk("No CEO information is present.")],
    }

    report = evaluate_retrieval(cases, lambda question: answers[question])

    assert report["evidence_recall_at_k"] == 2 / 3
    assert report["mean_reciprocal_rank"] == 0.5
    assert report["unsupported_retrieval_rate"] == 1.0


def test_retrieval_acceptance_checks_the_configured_quality_gates():
    report = {
        "evidence_recall_at_k": 5 / 6,
        "mean_reciprocal_rank": 5 / 6,
        "unsupported_retrieval_rate": 1.0,
    }

    acceptance = evaluate_retrieval_acceptance(
        report,
        k=5,
        required_k=5,
        min_evidence_recall_at_k=0.9,
        min_mrr=1.0,
        max_unsupported_retrieval_rate=0.1,
    )

    assert not acceptance["passed"]
    assert len(acceptance["failures"]) == 3
    assert [check["passed"] for check in acceptance["checks"]] == [False, False, False]


def test_retrieval_acceptance_requires_the_configured_k():
    report = {
        "evidence_recall_at_k": 1.0,
        "mean_reciprocal_rank": 1.0,
        "unsupported_retrieval_rate": 0.0,
    }

    acceptance = evaluate_retrieval_acceptance(
        report,
        k=3,
        required_k=5,
        min_evidence_recall_at_k=0.9,
        min_mrr=1.0,
        max_unsupported_retrieval_rate=0.1,
    )

    assert not acceptance["passed"]
    assert acceptance["checks"] == [
        {
            "metric": "evidence_recall_at_3",
            "actual": 1.0,
            "operator": ">=",
            "target": 0.9,
            "passed": True,
        },
        {
            "metric": "mean_reciprocal_rank",
            "actual": 1.0,
            "operator": ">=",
            "target": 1.0,
            "passed": True,
        },
        {
            "metric": "unsupported_retrieval_rate",
            "actual": 0.0,
            "operator": "<=",
            "target": 0.1,
            "passed": True,
        },
    ]


def test_end_to_end_metrics_call_query_once_and_check_citation_references():
    cases = [
        {
            "id": "answerable",
            "question": "capacity?",
            "expected_evidence": "holds 1.2 liters",
            "answerable": True,
        },
        {
            "id": "unsupported",
            "question": "CEO?",
            "expected_evidence": None,
            "answerable": False,
        },
    ]
    calls = []

    def query(case):
        calls.append(case["id"])
        if case["id"] == "answerable":
            return {
                "answer": "1.2 liters",
                "abstained": False,
                "latency_ms": 12.0,
                "usage": {"total_tokens": 8},
                "retrieved_chunks": [
                    {"chunk_id": "chunk-1", "content": "The kettle holds 1.2 liters."}
                ],
                "citations": [{"chunk_id": "chunk-1"}],
            }
        return {
            "answer": "Not enough information.",
            "abstained": True,
            "latency_ms": 10.0,
            "usage": {},
            "retrieved_chunks": [],
            "citations": [],
        }

    report = evaluate_end_to_end(cases, query)

    assert calls == ["answerable", "unsupported"]
    assert report["evidence_recall_at_k"] == 1.0
    assert report["abstention_accuracy"] == 1.0
    assert report["citation_reference_rate"] == 1.0
    assert report["answerable_citation_coverage"] == 1.0
    assert report["mean_latency_ms"] == 11.0
    assert report["mean_tokens_when_reported"] == 8.0
