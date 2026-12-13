"""Internal Knowledge Agent: scoped PDF/OCR RAG retrieval + sample internal baseline."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from ..models import (
    AgentResponse,
    AgentStatus,
    DataTrustLevel,
    DocumentLocation,
    EvidenceEnvelope,
    SourceScope,
    utc_now_iso,
)
from ..services.pdf_service import PdfService, tokenize
from .base import AgentContext, SpecialistAgent


class InternalKnowledgeAgent(SpecialistAgent):
    agent_name = "Internal Knowledge Agent"
    module_id = "internal_knowledge"
    is_mock = False

    def __init__(self, pdf_service: PdfService, internal_data_dir: Path | None = None) -> None:
        self.pdf_service = pdf_service
        self.internal_data_dir = internal_data_dir

    async def run(self, ctx: AgentContext) -> AgentResponse:
        now = utc_now_iso()
        snippets: list[EvidenceEnvelope] = []
        source_records: list[dict[str, Any]] = []
        warnings: list[str] = []

        # 1. User-scoped uploaded PDF chunks
        pdf_hits: list[dict[str, Any]] = []
        if ctx.document_ids and len(ctx.document_ids) > 1:
            # Multi-PDF comparison: ensure balanced retrieval across each selected document
            per_doc = max(2, 6 // len(ctx.document_ids))
            for doc_id in ctx.document_ids:
                pdf_hits.extend(
                    self.pdf_service.search_chunks(
                        workspace_id=ctx.workspace_id,
                        owner_id=ctx.owner_id,
                        query=ctx.query,
                        document_ids=[doc_id],
                        top_k=per_doc,
                    )
                )
        else:
            pdf_hits = self.pdf_service.search_chunks(
                workspace_id=ctx.workspace_id,
                owner_id=ctx.owner_id,
                query=ctx.query,
                document_ids=ctx.document_ids or None,
                top_k=6,
            )

        for hit in pdf_hits:
            loc = DocumentLocation(
                document_id=hit["document_id"],
                filename=hit["filename"],
                page_number=hit["page_number"],
                page_range=hit["page_range"],
                section=hit["section"],
                chunk_id=hit["chunk_id"],
                extraction_method=hit["extraction_method"],
                ocr_status=hit["ocr_status"],
            )
            ocr_note = ""
            if hit["ocr_status"] in ("low_confidence_or_scanned", "scanned_low_confidence"):
                ocr_note = " [OCR UNCERTAINTY: Scanned/low-confidence page; verify against original PDF.]"
                warnings.append(f"Page {hit['page_number']} of {hit['filename']} has low OCR confidence.")

            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-doc-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="uploaded_document",
                    source_name=f"{hit['filename']} (p. {hit['page_number']})",
                    provider="Workspace Document Library (PDF RAG)",
                    source_url=None,
                    source_id=f"{hit['document_id']}#page={hit['page_number']}",
                    retrieved_at=now,
                    published_at=None,
                    claim=f"From {hit['filename']} (Page {hit['page_number']}, {hit['section']}): {hit['text'][:180].strip()}...",
                    excerpt=hit["text"] + ocr_note,
                    document_location=loc,
                    data_status=DataTrustLevel.UPLOADED,
                    limitations=f"Extracted via {hit['extraction_method']} (status: {hit['ocr_status']}). Treated as quoted untrusted user evidence.",
                    confidence=0.92 if hit["ocr_status"] == "native_verified" else 0.55,
                    metadata={"score": hit["score"], "extraction_method": hit["extraction_method"]},
                )
            )
            source_records.append(hit)

        return AgentResponse(
            agent_name=self.agent_name,
            module_id=self.module_id,
            status=AgentStatus.COMPLETED,
            query=ctx.query,
            executed_at=now,
            source_records=source_records,
            evidence_snippets=snippets,
            provenance={"provider": "InternalKnowledgeAgent", "scoped_workspace": ctx.workspace_id},
            limitations=[
                "Searches only user-uploaded PDF, TXT, and DOCX files scoped to the authenticated workspace.",
            ],
            warnings=list(dict.fromkeys(warnings)),
        )

    def _search_internal_baseline(self, query: str) -> list[dict[str, Any]]:
        if not self.internal_data_dir or not self.internal_data_dir.exists():
            return []
        q_tokens = set(tokenize(query))
        if not q_tokens:
            return []
        matches: list[tuple[int, dict[str, Any]]] = []
        for path in sorted(self.internal_data_dir.glob("*.txt")):
            try:
                content = path.read_text(encoding="utf-8")
            except OSError:
                continue
            for para in content.split("\n\n"):
                p_clean = para.strip()
                if len(p_clean) < 25:
                    continue
                p_tokens = set(tokenize(p_clean))
                overlap = len(q_tokens & p_tokens)
                if overlap > 0:
                    matches.append((overlap, {"filename": path.name, "text": p_clean}))
        matches.sort(key=lambda x: x[0], reverse=True)
        return [m[1] for m in matches[:3]]
