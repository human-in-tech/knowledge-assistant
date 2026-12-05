from collections.abc import Callable, Iterable
import re
from typing import Any


def expected_evidence_records(case: dict) -> list[dict[str, str]]:
    """Normalize legacy single-quote labels and multi-passage labels."""
    expected = case.get("expected_evidence")
    if isinstance(expected, str) and expected.strip():
        record = {"quote": expected}
        if case.get("relevant_document"):
            record["source"] = case["relevant_document"]
        return [record]
    if isinstance(expected, list):
        return [
            record
            for record in expected
            if isinstance(record, dict)
            and isinstance(record.get("quote"), str)
            and record["quote"].strip()
        ]
    return []


def _chunk_value(chunk: Any, key: str, default: Any = "") -> Any:
    return chunk.get(key, default) if isinstance(chunk, dict) else getattr(chunk, key, default)


def _normalized_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold()


def _source_matches(expected_source: str | None, chunk: Any) -> bool:
    if not expected_source:
        return True
    expected = expected_source.replace("\\", "/").casefold()
    candidates = [
        str(_chunk_value(chunk, "document_name", "")).replace("\\", "/").casefold(),
        str(_chunk_value(chunk, "filename", "")).replace("\\", "/").casefold(),
        str(_chunk_value(chunk, "source_uri", "")).replace("\\", "/").casefold(),
    ]
    return any(
        candidate == expected
        or candidate.endswith("/" + expected)
        or candidate.rsplit("/", 1)[-1] == expected.rsplit("/", 1)[-1]
        for candidate in candidates
        if candidate
    )


def evidence_item_ranks(chunks: Iterable[Any], records: list[dict[str, str]]) -> list[int | None]:
    chunk_list = list(chunks)
    ranks: list[int | None] = []
    for evidence in records:
        needle = _normalized_text(evidence["quote"])
        source = evidence.get("source")
        rank = next(
            (
                index
                for index, chunk in enumerate(chunk_list, start=1)
                if needle in _normalized_text(str(_chunk_value(chunk, "content")))
                and _source_matches(source, chunk)
            ),
            None,
        )
        ranks.append(rank)
    return ranks


def evidence_rank(
    chunks: Iterable[Any], expected_evidence: str | list[dict[str, str]] | None
) -> int | None:
    """Return the rank of the first required evidence passage found in the results."""
    if isinstance(expected_evidence, str):
        records = [{"quote": expected_evidence}]
    elif isinstance(expected_evidence, list):
        records = expected_evidence
    else:
        return None
    ranks = evidence_item_ranks(chunks, records)
    found = [rank for rank in ranks if rank is not None]
    return min(found) if found else None


def evaluate_retrieval(cases: list[dict], retrieve: Callable[[str], list[Any]]) -> dict:
    case_results = []
    answerable_count = 0
    evidence_hits = 0
    evidence_items = 0
    evidence_item_hits = 0
    reciprocal_rank_sum = 0.0
    unsupported_count = 0
    unsupported_with_results = 0

    for case in cases:
        chunks = retrieve(case["question"])
        answerable = case.get("answerable", True)
        records = expected_evidence_records(case)
        item_ranks = evidence_item_ranks(chunks, records)
        rank = min((value for value in item_ranks if value is not None), default=None)
        required_hits = sum(value is not None for value in item_ranks)
        complete_hit = bool(item_ranks) and required_hits == len(item_ranks)
        if answerable:
            answerable_count += 1
            evidence_hits += int(complete_hit)
            reciprocal_rank_sum += 1 / rank if rank else 0
            evidence_items += len(item_ranks)
            evidence_item_hits += required_hits
        else:
            unsupported_count += 1
            unsupported_with_results += int(bool(chunks))
        case_results.append(
            {
                "id": case["id"],
                "evidence_hit_at_k": complete_hit,
                "complete_evidence_hit_at_k": complete_hit,
                "evidence_rank": rank,
                "evidence_item_ranks": [
                    {"source": item.get("source"), "rank": item_rank}
                    for item, item_rank in zip(records, item_ranks, strict=True)
                ],
                "required_evidence_count": len(item_ranks),
                "retrieved_evidence_count": required_hits,
                "required_evidence_coverage": required_hits / len(item_ranks)
                if item_ranks
                else None,
                "retrieved_count": len(chunks),
                "answerable": answerable,
            }
        )

    return {
        "evidence_recall_at_k": evidence_hits / answerable_count if answerable_count else None,
        "required_evidence_recall_at_k": evidence_item_hits / evidence_items
        if evidence_items
        else None,
        "mean_reciprocal_rank": reciprocal_rank_sum / answerable_count
        if answerable_count
        else None,
        "unsupported_retrieval_rate": unsupported_with_results / unsupported_count
        if unsupported_count
        else None,
        "cases": len(cases),
        "answerable_cases": answerable_count,
        "unsupported_cases": unsupported_count,
        "case_results": case_results,
    }


def evaluate_retrieval_acceptance(
    report: dict,
    *,
    k: int,
    required_k: int,
    min_evidence_recall_at_k: float,
    min_mrr: float,
    max_unsupported_retrieval_rate: float,
) -> dict:
    """Compare a retrieval report with the configured quality gates."""
    checks = [
        {
            "metric": f"evidence_recall_at_{k}",
            "actual": report["evidence_recall_at_k"],
            "operator": ">=",
            "target": min_evidence_recall_at_k,
        },
        {
            "metric": "mean_reciprocal_rank",
            "actual": report["mean_reciprocal_rank"],
            "operator": ">=",
            "target": min_mrr,
        },
        {
            "metric": "unsupported_retrieval_rate",
            "actual": report["unsupported_retrieval_rate"],
            "operator": "<=",
            "target": max_unsupported_retrieval_rate,
        },
    ]
    failures = []
    if k != required_k:
        failures.append(f"Evaluation must run with k={required_k}; received k={k}")
    for check in checks:
        actual = check["actual"]
        passed = actual is not None and (
            actual >= check["target"] if check["operator"] == ">=" else actual <= check["target"]
        )
        check["passed"] = passed
        if not passed:
            failures.append(
                f"{check['metric']}={actual} does not meet {check['operator']} {check['target']}"
            )
    return {
        "passed": not failures,
        "required_k": required_k,
        "checks": checks,
        "failures": failures,
    }


def evaluate_end_to_end(
    cases: list[dict],
    query: Callable[[dict], dict],
    judge: Callable[[dict, dict], dict] | None = None,
    on_query_complete: Callable[[dict, dict], None] | None = None,
    on_case_complete: Callable[[dict, dict, dict | None], None] | None = None,
) -> dict:
    results = []
    for case in cases:
        result = query(case)
        if on_query_complete:
            on_query_complete(case, result)
        judge_result = judge(case, result) if judge else None
        if on_case_complete:
            on_case_complete(case, result, judge_result)
        results.append((case, result, judge_result))
    retrieved_results = iter(result["retrieved_chunks"] for _, result, _ in results)
    retrieval_summary = evaluate_retrieval(
        cases, lambda _question: next(retrieved_results)
    )
    case_results = []
    abstention_correct = 0
    citations_reference_retrieval = 0
    answerable_citation_coverage = 0
    total_latency_ms = 0.0
    total_tokens = 0
    token_samples = 0
    judge_latency_ms = 0.0
    judge_latency_samples = 0
    judge_tokens = 0
    judge_token_samples = 0

    judge_scores: dict[str, list[int]] = {}
    judge_flagged_ids = []
    judge_unscorable_ids = []
    for (case, result, judge_result), retrieval_case in zip(
        results, retrieval_summary["case_results"], strict=True
    ):
        retrieved_ids = {chunk["chunk_id"] for chunk in result["retrieved_chunks"]}
        cited_ids = {citation["chunk_id"] for citation in result["citations"]}
        citation_valid = cited_ids.issubset(retrieved_ids)
        abstention_ok = bool(result["abstained"]) == (not case.get("answerable", True))
        abstention_correct += int(abstention_ok)
        citations_reference_retrieval += int(citation_valid)
        if case.get("answerable", True):
            answerable_citation_coverage += int(bool(cited_ids) and citation_valid)
        total_latency_ms += float(result.get("latency_ms", 0))
        if judge_result is not None:
            judge_latency_ms += float(judge_result.get("latency_ms", 0))
            judge_latency_samples += 1
            judge_usage = judge_result.get("usage", {})
            judge_usage_tokens = judge_usage.get("total_tokens") or judge_usage.get(
                "totalTokenCount"
            )
            if judge_usage_tokens is not None:
                judge_tokens += int(judge_usage_tokens)
                judge_token_samples += 1
            if judge_result.get("status") != "scored":
                judge_unscorable_ids.append(case["id"])
            scores = judge_result.get("scores") or {}
            for dimension, score in scores.items():
                if isinstance(score, int) and not isinstance(score, bool):
                    judge_scores.setdefault(dimension, []).append(score)
            if judge_result.get("flagged"):
                judge_flagged_ids.append(case["id"])
        usage = result.get("usage", {})
        tokens = usage.get("total_tokens") or usage.get("totalTokenCount")
        if tokens is not None:
            total_tokens += int(tokens)
            token_samples += 1
        case_results.append(
            {
                "id": case["id"],
                "category": case.get("category"),
                "question": case["question"],
                "expected_answer": case.get("expected_answer"),
                "expected_evidence": expected_evidence_records(case),
                "answer": result["answer"],
                "abstained": bool(result["abstained"]),
                "generation_model": result.get("model"),
                "abstention_correct": abstention_ok,
                "citations_reference_retrieval": citation_valid,
                "citation_count": len(cited_ids),
                "evidence_hit_at_k": retrieval_case["evidence_hit_at_k"],
                "evidence_rank": retrieval_case["evidence_rank"],
                "required_evidence_count": retrieval_case["required_evidence_count"],
                "retrieved_evidence_count": retrieval_case["retrieved_evidence_count"],
                "citation_details": [
                    {
                        "chunk_id": citation.get("chunk_id"),
                        "document_name": citation.get("document_name"),
                        "source_uri": citation.get("source_uri"),
                        "page_number": citation.get("page_number"),
                        "content": citation.get("content", "")[:3000],
                    }
                    for citation in result.get("citations", [])
                ],
                "judge": judge_result,
            }
        )

    count = len(cases)
    answerable_count = retrieval_summary["answerable_cases"]
    report = {
        "evidence_recall_at_k": retrieval_summary["evidence_recall_at_k"],
        "required_evidence_recall_at_k": retrieval_summary[
            "required_evidence_recall_at_k"
        ],
        "mean_reciprocal_rank": retrieval_summary["mean_reciprocal_rank"],
        "unsupported_retrieval_rate": retrieval_summary["unsupported_retrieval_rate"],
        "abstention_accuracy": abstention_correct / count if count else None,
        "citation_reference_rate": citations_reference_retrieval / count if count else None,
        "answerable_citation_coverage": answerable_citation_coverage / answerable_count
        if answerable_count
        else None,
        "mean_latency_ms": round(total_latency_ms / count, 2) if count else None,
        "mean_tokens_when_reported": round(total_tokens / token_samples, 2)
        if token_samples
        else None,
        "mean_judge_latency_ms": round(judge_latency_ms / judge_latency_samples, 2)
        if judge_latency_samples
        else None,
        "mean_judge_tokens_when_reported": round(judge_tokens / judge_token_samples, 2)
        if judge_token_samples
        else None,
        "cases": count,
        "case_results": case_results,
    }
    if judge is not None:
        report["judge_summary"] = {
            "status": "diagnostic_only",
            "scored_cases": count - len(judge_unscorable_ids),
            "unscorable_cases": len(judge_unscorable_ids),
            "unscorable_ids": judge_unscorable_ids,
            "flagged_cases": len(judge_flagged_ids),
            "flagged_ids": judge_flagged_ids,
            "mean_scores": {
                dimension: round(sum(scores) / len(scores), 3)
                for dimension, scores in judge_scores.items()
                if scores
            },
        }
    return report
