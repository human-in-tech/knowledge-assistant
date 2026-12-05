"""Shared source selection helpers for local evaluation runs."""

from collections.abc import Iterable

from evaluation.metrics import expected_evidence_records


def required_source_names(cases: list[dict]) -> set[str]:
    sources = set()
    for case in cases:
        if isinstance(case.get("relevant_document"), str) and case["relevant_document"].strip():
            sources.add(case["relevant_document"])
        sources.update(
            evidence["source"]
            for evidence in expected_evidence_records(case)
            if evidence.get("source")
        )
    return sources


def select_evaluation_documents(
    documents: Iterable[dict], cases: list[dict], source_namespace: str | None = None
) -> list[dict]:
    """Select all documents in a namespace, or the exact legacy sources in a flat corpus."""
    documents = list(documents)
    required_sources = required_source_names(cases)
    if source_namespace:
        prefix = source_namespace.rstrip("/") + "/"
        selected = [
            document
            for document in documents
            if str(document.get("source_uri", "")).startswith(prefix)
        ]
        if not selected:
            raise RuntimeError(f"No indexed documents found in namespace '{prefix}'")
        indexed_names = {document.get("filename") for document in selected}
        missing = sorted(required_sources - indexed_names)
        if missing:
            raise RuntimeError(
                f"Evaluation evidence sources are missing from '{prefix}': {', '.join(missing)}"
            )
    else:
        selected = [
            document
            for document in documents
            if document.get("source_uri") in required_sources
            or document.get("filename") in required_sources
        ]
        indexed_names = {
            document.get("filename") or document.get("source_uri") for document in selected
        }
        missing = sorted(required_sources - indexed_names)
        if missing:
            raise RuntimeError(
                "Evaluation documents are missing; provide a source namespace or index these "
                f"sources first: {', '.join(missing)}"
            )

    incomplete = [
        document.get("filename", document.get("source_uri", "(unknown)"))
        for document in selected
        if document.get("status", "indexed") != "indexed"
    ]
    if incomplete:
        raise RuntimeError(
            "Evaluation documents are not fully indexed: " + ", ".join(sorted(incomplete))
        )
    return sorted(selected, key=lambda document: document.get("filename", ""))
