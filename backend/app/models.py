"""Canonical Pydantic data models matching the PharmaNex PRD v1.0."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DataTrustLevel(str, Enum):
    LIVE = "live"
    UPLOADED = "uploaded"
    CACHED = "cached"
    MOCK = "mock"
    SAMPLE = "sample"
    DERIVED = "derived"
    UNAVAILABLE = "unavailable"


class SourceScope(str, Enum):
    UPLOADED_DOCUMENTS = "uploaded_documents"
    PHARMANEX_RESEARCH = "pharmanex_research"
    ALL_SOURCES = "all_sources"


class ResponseMode(str, Enum):
    CONCISE = "concise"
    EXPANDED = "expanded"


class AgentStatus(str, Enum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"


class DocumentStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"
    DELETED = "deleted"


class ModuleId(str, Enum):
    CLINICAL_TRIALS = "clinical_trials"
    RESEARCH = "research"
    PATENTS = "patents"
    MARKET = "market"
    SUPPLY_CHAIN = "supply_chain"
    INTERNAL_KNOWLEDGE = "internal_knowledge"


class DocumentLocation(BaseModel):
    document_id: str
    filename: str
    page_number: int | None = None
    page_range: str | None = None
    section: str | None = None
    chunk_id: str | None = None
    extraction_method: str | None = None
    ocr_status: str | None = None


class EvidenceEnvelope(BaseModel):
    """Common evidence envelope (PRD Section 9.1)."""

    evidence_id: str
    agent_name: str
    module_id: str
    source_type: str
    source_name: str
    provider: str
    source_url: str | None = None
    source_id: str | None = None
    retrieved_at: str
    published_at: str | None = None
    claim: str
    excerpt: str
    document_location: DocumentLocation | None = None
    data_status: DataTrustLevel
    limitations: str
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentResponse(BaseModel):
    """Logical specialist agent contract (PRD Section 7.3)."""

    agent_name: str
    module_id: str
    status: AgentStatus
    query: str
    executed_at: str
    duration_ms: int = 0
    source_records: list[dict[str, Any]] = Field(default_factory=list)
    evidence_snippets: list[EvidenceEnvelope] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_details: str | None = None


class AtomRecord(BaseModel):
    id: int
    element: str
    x: float
    y: float
    z: float
    charge: int = 0


class BondRecord(BaseModel):
    id: int
    from_atom: int
    to_atom: int
    order: int = 1  # 1=single, 2=double, 3=triple, 4=aromatic
    stereo: str | None = None


class CompoundStructure(BaseModel):
    compound_id: str
    canonical_name: str
    formula: str
    molecular_weight: float | None = None
    smiles: str | None = None
    inchi_key: str | None = None
    pubchem_cid: int | None = None
    structure_source: str
    conformer_available: bool
    availability_status: str
    stereochemistry_note: str | None = None
    atoms: list[AtomRecord] = Field(default_factory=list)
    bonds: list[BondRecord] = Field(default_factory=list)


class CompoundSummary(BaseModel):
    compound_id: str
    canonical_name: str
    synonyms: list[str] = Field(default_factory=list)
    registry_identifiers: dict[str, str] = Field(default_factory=dict)
    formula: str | None = None
    molecular_weight: float | None = None
    therapeutic_class: str | None = None
    structure_source: str
    conformer_available: bool
    resolution_status: str  # exact, alias, ambiguous, external_live
    ambiguity_note: str | None = None


class CompoundSearchResponse(BaseModel):
    query: str
    ambiguous: bool = False
    ambiguity_note: str | None = None
    results: list[CompoundSummary] = Field(default_factory=list)


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(..., min_length=1, max_length=8000)
    selected_compound_id: str | None = None
    selected_module: str | None = None
    document_ids: list[str] = Field(default_factory=list)
    source_scope: SourceScope = SourceScope.ALL_SOURCES
    response_mode: ResponseMode = ResponseMode.CONCISE
    client_request_key: str | None = None


class ChatAcceptedResponse(BaseModel):
    request_id: str
    conversation_id: str
    stream_url: str
    status: str = "accepted"


class ConflictRecord(BaseModel):
    topic: str
    description: str
    sources: list[str]
    possible_reasons: list[str]


class DocumentMetadata(BaseModel):
    document_id: str
    workspace_id: str
    owner_id: str
    filename: str
    checksum: str
    size_bytes: int
    page_count: int
    mime_type: str
    ingestion_status: DocumentStatus
    ocr_status: str = "not_required"
    ocr_pages: int = 0
    native_pages: int = 0
    chunk_count: int = 0
    error_message: str | None = None
    created_at: str
    updated_at: str


class DocumentPagePreview(BaseModel):
    document_id: str
    filename: str
    page_number: int
    page_count: int
    extraction_method: str
    ocr_status: str
    text: str


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    selected_compound_id: str | None = None
    selected_compound_name: str | None = None
    status: str
    created_at: str
    updated_at: str
    message_count: int = 0


class MessageRecord(BaseModel):
    message_id: str
    conversation_id: str
    role: str
    content: str
    attachments: list[str] = Field(default_factory=list)
    request_id: str | None = None
    created_at: str
    completion_status: str = "completed"
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReportRequest(BaseModel):
    request_id: str
    conversation_id: str
    title: str | None = None


class ReportDetail(BaseModel):
    report_id: str
    conversation_id: str
    request_id: str
    title: str
    question: str
    compound_context: dict[str, Any] = Field(default_factory=dict)
    executive_summary: str
    scope_and_sources: list[dict[str, Any]] = Field(default_factory=list)
    findings_by_domain: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    evidence_table: list[dict[str, Any]] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    limitations_and_gaps: list[str] = Field(default_factory=list)
    mock_warnings: list[str] = Field(default_factory=list)
    version: str = "1.0"
    generated_at: str
    pdf_url: str


class UserContext(BaseModel):
    user_id: str
    workspace_id: str
    display_name: str
    role: str
