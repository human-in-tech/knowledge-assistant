"""Run a sequential local API baseline and same-model diagnostic quality judge."""

import argparse
import hashlib
import json
import random
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.generation.service import AnswerService
from evaluation.datasets import select_evaluation_documents
from evaluation.judging import judge_answer
from evaluation.metrics import evaluate_end_to_end, evaluate_retrieval_acceptance
from evaluation.run_retrieval import load_dataset

REVIEW_CATEGORIES = (
    "direct",
    "cross_document",
    "version_conflict",
    "unsupported",
    "prompt_injection",
)
REVIEW_SAMPLE_SEED = 20261127
MIN_PROVIDER_INTERVAL_SECONDS = 5.0
RATE_LIMIT_RETRY_DELAYS = (30.0, 60.0, 90.0)
API_QUERY_TIMEOUT_SECONDS = 300


def _configured_model() -> str:
    settings = get_settings()
    return (
        settings.gemini_model
        if settings.llm_provider.lower() == "gemini"
        else settings.openrouter_model
    )


def _checkpoint_path(report_path: Path) -> Path:
    return report_path.with_suffix(report_path.suffix + ".checkpoint.json")


def _write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    temporary_path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _sample_review_ids(cases: list[dict]) -> list[str]:
    by_category = {
        category: sorted(
            (case for case in cases if case.get("category") == category),
            key=lambda case: case["id"],
        )
        for category in REVIEW_CATEGORIES
    }
    missing = [category for category, values in by_category.items() if not values]
    if missing:
        raise ValueError(f"Cannot make the stratified sample; missing categories: {missing}")

    chooser = random.Random(REVIEW_SAMPLE_SEED)
    selected = [chooser.choice(by_category[category]) for category in REVIEW_CATEGORIES]
    direct_remaining = [
        case for case in by_category["direct"] if case["id"] not in {item["id"] for item in selected}
    ]
    if not direct_remaining:
        raise ValueError("The six-case review sample needs a second direct case")
    selected.append(chooser.choice(direct_remaining))
    return [case["id"] for case in selected]


def main(
    dataset_path: Path,
    api_url: str,
    source_namespace: str,
    k: int,
    report_path: Path,
    judge_enabled: bool = True,
    resume: bool = False,
    retry_unscorable: bool = False,
    max_provider_calls: int = 40,
    allow_nonfree_model: bool = False,
) -> dict:
    if k < 1:
        raise ValueError("k must be at least 1")
    if max_provider_calls < 1:
        raise ValueError("max_provider_calls must be at least 1")
    if not report_path:
        raise ValueError("A report path is required for checkpointed evaluation")
    configured_model = _configured_model()
    free_model = configured_model.endswith(":free")
    if not free_model and not allow_nonfree_model:
        raise ValueError(
            f"Configured model '{configured_model}' is not marked free. "
            "Select the approved :free model or explicitly pass --allow-nonfree-model."
        )

    cases = load_dataset(dataset_path)
    api_root = api_url.rstrip("/")
    response = httpx.get(f"{api_root}/health", timeout=15)
    response.raise_for_status()
    if response.json().get("status") != "ok":
        raise RuntimeError("Local API health check did not return status=ok")
    documents_response = httpx.get(f"{api_root}/documents", timeout=30)
    documents_response.raise_for_status()
    documents = select_evaluation_documents(
        documents_response.json(), cases, source_namespace=source_namespace
    )
    document_ids = [document["id"] for document in documents]

    settings = get_settings()
    metadata = {
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "k": k,
        "api_url": api_root,
        "source_namespace": source_namespace.rstrip("/") + "/",
        "configured_model": configured_model,
        "judge_enabled": judge_enabled,
    }
    checkpoint_path = _checkpoint_path(report_path)
    if checkpoint_path.exists():
        if not resume:
            raise FileExistsError(
                f"Checkpoint already exists at {checkpoint_path}; pass --resume or choose a new report path"
            )
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if checkpoint.get("metadata") != metadata:
            raise ValueError("Checkpoint settings do not match this dataset/API/model configuration")
        completed = checkpoint.get("completed", {})
        if not isinstance(completed, dict):
            raise ValueError("Evaluation checkpoint has an invalid completed-case map")
    else:
        if resume:
            raise FileNotFoundError(f"No checkpoint exists at {checkpoint_path}")
        if report_path.exists():
            raise FileExistsError(
                f"Report already exists at {report_path}; choose a new path to preserve it"
            )
        completed = {}

    rate_limited_checkpoint = any(
        "429" in str(entry.get("judge_result", {}).get("reason", ""))
        or "429" in str(entry.get("provider_error", ""))
        for entry in completed.values()
    )
    if rate_limited_checkpoint and not retry_unscorable:
        raise SystemExit(
            "Checkpoint contains OpenRouter 429 results. Resume after the rate limit resets "
            "with --resume --retry-unscorable, or choose another configured model."
        )

    last_provider_request = 0.0
    provider_calls_this_run = 0

    def reserve_provider_call() -> None:
        nonlocal provider_calls_this_run
        if provider_calls_this_run >= max_provider_calls:
            raise RuntimeError(
                f"Reached the per-run safety budget of {max_provider_calls} provider requests. "
                "The partial checkpoint is saved; resume it in another batch."
            )
        provider_calls_this_run += 1

    def wait_for_provider_slot() -> None:
        nonlocal last_provider_request
        elapsed = time.monotonic() - last_provider_request
        if last_provider_request and elapsed < MIN_PROVIDER_INTERVAL_SECONDS:
            time.sleep(MIN_PROVIDER_INTERVAL_SECONDS - elapsed)
        last_provider_request = time.monotonic()

    def save_checkpoint() -> None:
        _write_json_atomic(
            checkpoint_path,
            {
                "metadata": metadata,
                "updated_at": datetime.now(UTC).isoformat(),
                "completed": completed,
            },
        )

    def query(case: dict) -> dict:
        nonlocal provider_calls_this_run
        cached = completed.get(case["id"], {}).get("query_result")
        if cached is not None:
            return cached
        retry_count = 0 if free_model else len(RATE_LIMIT_RETRY_DELAYS)
        api_response = None
        for attempt in range(retry_count + 1):
            wait_for_provider_slot()
            reserve_provider_call()
            try:
                api_response = httpx.post(
                    f"{api_root}/query",
                    json={"query": case["question"], "top_k": k, "document_ids": document_ids},
                    timeout=API_QUERY_TIMEOUT_SECONDS,
                )
            except httpx.TimeoutException as exc:
                completed.setdefault(case["id"], {})["provider_error"] = (
                    f"Local API query timed out after {API_QUERY_TIMEOUT_SECONDS} seconds; "
                    "provider outcome is unknown and this case can be retried from the checkpoint."
                )
                save_checkpoint()
                raise RuntimeError(
                    f"Local API query timed out for {case['id']} after "
                    f"{API_QUERY_TIMEOUT_SECONDS} seconds. The checkpoint is saved; "
                    "resume it to retry this case."
                ) from exc
            try:
                api_response.raise_for_status()
            except httpx.HTTPStatusError:
                try:
                    detail = str(api_response.json().get("detail", ""))
                except (ValueError, AttributeError):
                    detail = ""
                limited = api_response.status_code in {429, 502} and re.search(r"\b429\b", detail)
                if limited and free_model:
                    completed.setdefault(case["id"], {})["provider_error"] = (
                        "OpenRouter returned HTTP 429 for the configured free model"
                    )
                    save_checkpoint()
                    raise RuntimeError(
                        "OpenRouter returned HTTP 429 for the configured free model. "
                        "The partial run is checkpointed; wait for its limit to reset before resuming."
                    ) from None
                if not limited or attempt == retry_count:
                    raise
                delay = RATE_LIMIT_RETRY_DELAYS[attempt]
                print(
                    f"OpenRouter rate limit on {case['id']}; retrying after {delay:.0f}s.",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
        if api_response is None:
            raise RuntimeError(f"No API response for case {case['id']}")
        result = api_response.json()
        required_fields = {"answer", "abstained", "citations", "retrieved_chunks"}
        if not isinstance(result, dict) or not required_fields.issubset(result):
            raise RuntimeError(f"API returned an incomplete response for case {case['id']}")
        if result.get("model") is None:
            provider_calls_this_run -= 1
        completed.setdefault(case["id"], {})["query_result"] = result
        save_checkpoint()
        return result

    judge_provider = AnswerService().provider if judge_enabled else None

    def judge(case: dict, result: dict) -> dict:
        cached = completed.get(case["id"], {}).get("judge_result")
        retry_cached_rate_limit = (
            isinstance(cached, dict)
            and cached.get("status") == "unscorable"
            and "429" in str(cached.get("reason", ""))
        )
        if cached is not None and (not retry_cached_rate_limit or not retry_unscorable):
            return cached
        retry_count = 0 if free_model else len(RATE_LIMIT_RETRY_DELAYS)
        judged = None
        for attempt in range(retry_count + 1):
            wait_for_provider_slot()
            reserve_provider_call()
            judged = judge_answer(judge_provider, case, result)
            limited = judged.get("status") == "unscorable" and "429" in str(
                judged.get("reason", "")
            )
            if limited and free_model:
                completed.setdefault(case["id"], {})["judge_result"] = judged
                save_checkpoint()
                raise RuntimeError(
                    "OpenRouter returned HTTP 429 for the configured free model. "
                    "The partial run is checkpointed; wait for its limit to reset before resuming."
                ) from None
            if not limited or attempt == retry_count:
                break
            delay = RATE_LIMIT_RETRY_DELAYS[attempt]
            print(
                f"OpenRouter judge rate limit on {case['id']}; retrying after {delay:.0f}s.",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
        if judged is None:
            raise RuntimeError(f"No judge result for case {case['id']}")
        completed.setdefault(case["id"], {})["judge_result"] = judged
        save_checkpoint()
        return judged

    def on_case_complete(case: dict, result: dict, judge_result: dict | None) -> None:
        completed.setdefault(case["id"], {})["query_result"] = result
        if judge_enabled:
            completed[case["id"]]["judge_result"] = judge_result
        save_checkpoint()
        position = next(
            index
            for index, candidate in enumerate(cases, start=1)
            if candidate["id"] == case["id"]
        )
        judge_status = judge_result.get("status") if judge_result else "skipped"
        print(
            f"Completed {position}/{len(cases)}: {case['id']} (judge={judge_status})",
            file=sys.stderr,
            flush=True,
        )

    report = evaluate_end_to_end(
        cases,
        query,
        judge=judge if judge_enabled else None,
        on_case_complete=on_case_complete,
    )
    report["k"] = k
    report["api_url"] = api_root
    report["source_namespace"] = metadata["source_namespace"]
    report["indexed_document_count"] = len(documents)
    settings = get_settings()
    report["retrieval_configuration"] = {
        "similarity_threshold": settings.similarity_threshold,
        "full_query_term_coverage": settings.min_query_term_coverage,
        "clause_query_term_coverage": min(settings.min_query_term_coverage, 0.3),
        "candidate_multiplier": settings.retrieval_candidate_multiplier,
        "query_expansion": "full query plus meaningful clauses with reciprocal-rank fusion",
    }
    report["execution"] = {
        "order": "dataset order",
        "concurrency": 1,
        "minimum_provider_request_interval_seconds": MIN_PROVIDER_INTERVAL_SECONDS,
        "rate_limit_retry_delays_seconds": list(RATE_LIMIT_RETRY_DELAYS),
        "free_model_429_policy": "pause and preserve checkpoint without retrying",
        "provider_requests_this_run": provider_calls_this_run,
        "provider_request_budget_this_run": max_provider_calls,
        "free_model_request_budget_this_run": max_provider_calls if free_model else None,
        "resumable_checkpoint": str(checkpoint_path),
    }
    report["answer_quality_gate"] = {
        "status": "not_set",
        "reason": "The first same-model judge run is diagnostic; human review is pending.",
    }
    report["judge_configuration"] = {
        "enabled": judge_enabled,
        "configured_model": configured_model if judge_enabled else None,
        "status": "diagnostic_only" if judge_enabled else "not_run",
        "model_scored_dimensions": ["correctness", "grounding", "citation_support"]
        if judge_enabled
        else [],
        "abstention_score_source": "deterministic_from_answerable_label"
        if judge_enabled
        else None,
        "flag_rule": "judge flag or any score <= 2; unscorable cases are flagged",
    }
    report["acceptance"] = evaluate_retrieval_acceptance(
        report,
        k=k,
        required_k=settings.evaluation_recall_k,
        min_evidence_recall_at_k=settings.evaluation_min_evidence_recall_at_k,
        min_mrr=settings.evaluation_min_mrr,
        max_unsupported_retrieval_rate=settings.evaluation_max_unsupported_retrieval_rate,
    )

    sample_ids = _sample_review_ids(cases)
    case_by_id = {case["id"]: case for case in report["case_results"]}
    flagged_ids = set(report.get("judge_summary", {}).get("flagged_ids", []))
    flagged_ids.update(report.get("judge_summary", {}).get("unscorable_ids", []))
    review_ids = [
        case["id"]
        for case in cases
        if case["id"] in set(sample_ids) or case["id"] in flagged_ids
    ]
    report["human_review"] = {
        "sample_seed": REVIEW_SAMPLE_SEED,
        "sample_case_ids": sample_ids,
        "sample_rule": (
            "One deterministic case from each of five categories plus a second direct case"
        ),
        "flagged_case_ids": [case["id"] for case in cases if case["id"] in flagged_ids],
        "review_case_ids": review_ids,
        "review_cases": [case_by_id[case_id] for case_id in review_ids],
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    checkpoint_path.unlink(missing_ok=True)
    print(f"End-to-end report saved to {report_path}", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--source-namespace", default="synthetic-consultancy/v1")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("evaluation/reports/consultancy-end-to-end-baseline-2026-11-27.json"),
    )
    parser.add_argument("--skip-judge", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-unscorable", action="store_true")
    parser.add_argument("--max-provider-calls", type=int, default=40)
    parser.add_argument("--allow-nonfree-model", action="store_true")
    args = parser.parse_args()
    try:
        main(
            args.dataset,
            args.api_url,
            args.source_namespace,
            args.k,
            args.report,
            judge_enabled=not args.skip_judge,
            resume=args.resume,
            retry_unscorable=args.retry_unscorable,
            max_provider_calls=args.max_provider_calls,
            allow_nonfree_model=args.allow_nonfree_model,
        )
    except (FileExistsError, FileNotFoundError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Evaluation stopped safely: {exc}\n")
