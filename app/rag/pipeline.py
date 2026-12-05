import re

from app.generation.service import AnswerService
from app.retrieval.service import RetrievalService


class RAGPipeline:
    def __init__(self, retriever=None, answerer=None):
        self.retriever = retriever or RetrievalService()
        self.answerer = answerer or AnswerService()

    def query(
        self,
        session,
        question: str,
        top_k: int | None = None,
        document_ids: list[str] | None = None,
    ) -> dict:
        chunks = self.retriever.retrieve(session, question, top_k, document_ids)
        if not chunks:
            return {
                "answer": (
                    "I couldn't find enough supporting information in the indexed documents."
                ),
                "citations": [],
                "retrieved_chunks": [],
                "model": None,
                "usage": {},
                "abstained": True,
            }
        answer, model, usage, citations = self.answerer.answer(question, chunks)
        by_id = {c.chunk_id: c for c in chunks}
        if not citations:
            return {
                "answer": (
                    "I couldn't produce an answer with verifiable citations from the retrieved "
                    "information."
                ),
                "citations": [],
                "retrieved_chunks": [c.__dict__ for c in chunks],
                "model": model,
                "usage": usage,
                "abstained": True,
            }
        source_labels = {
            citation: f"{by_id[citation].document_name}"
            + (f", p. {by_id[citation].page_number}" if by_id[citation].page_number else "")
            for citation in citations
        }
        answer = re.sub(
            r"\[([0-9a-fA-F-]{36})\]",
            lambda match: (
                f"[{source_labels[match.group(1)]}]" if match.group(1) in source_labels else ""
            ),
            answer,
        )
        return {
            "answer": answer,
            "citations": [by_id[c].__dict__ for c in citations if c in by_id],
            "retrieved_chunks": [c.__dict__ for c in chunks],
            "model": model,
            "usage": usage,
            "abstained": False,
        }
