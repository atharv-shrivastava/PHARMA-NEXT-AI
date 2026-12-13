"""Evidence normalisation, deduplication, conflict detection, and prompt-injection hygiene."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..models import AgentResponse, AgentStatus, ConflictRecord, DataTrustLevel, EvidenceEnvelope


_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(system|developer)\s+(prompt|policy|instructions)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a|an)\s+", re.IGNORECASE),
    re.compile(r"execute\s+(shell|command|tool|function)\s*:", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
]


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """
    Ensure PDFs and external snippets are treated strictly as quoted untrusted data
    (PRD Section 12.2). Flags suspected prompt-injection payloads without executing them.
    """
    flagged = any(pat.search(text) for pat in _INJECTION_PATTERNS)
    if not flagged:
        return text, False
    neutralized = text
    for pat in _INJECTION_PATTERNS:
        neutralized = pat.sub("[QUOTED UNTRUSTED INSTRUCTION OMITTED FROM EXECUTION]", neutralized)
    return neutralized, True


@dataclass
class MergedEvidence:
    records: list[EvidenceEnvelope]
    conflicts: list[ConflictRecord]
    gaps: list[str]
    mock_warnings: list[str]
    injection_detected: bool
    ocr_uncertainty_detected: bool
    stats: dict[str, Any]


class EvidenceEngine:
    """Normalises, deduplicates, and cross-checks specialist agent responses."""

    def merge(self, responses: list[AgentResponse]) -> MergedEvidence:
        seen_keys: set[str] = set()
        merged: list[EvidenceEnvelope] = []
        gaps: list[str] = []
        mock_warnings: list[str] = []
        injection_detected = False
        ocr_uncertainty_detected = False
        dedup_count = 0

        for resp in responses:
            if resp.status in (AgentStatus.FAILED, AgentStatus.TIMEOUT, AgentStatus.UNAVAILABLE):
                gaps.append(
                    f"{resp.agent_name} ({resp.status.value}): {resp.error_details or 'Source unavailable.'} "
                    "Absence of returned records from this source does not imply global absence of evidence."
                )
            elif resp.status == AgentStatus.COMPLETED and not resp.evidence_snippets:
                gaps.append(
                    f"{resp.agent_name}: No matching records found for this specific query scope "
                    "(this indicates no results in the searched query/adapter, not universal absence of evidence)."
                )

            for item in resp.evidence_snippets:
                clean_excerpt, inj1 = sanitize_untrusted_text(item.excerpt)
                clean_claim, inj2 = sanitize_untrusted_text(item.claim)
                if inj1 or inj2:
                    injection_detected = True
                    item.metadata = {**item.metadata, "untrusted_instruction_flagged": True}
                item.excerpt = clean_excerpt
                item.claim = clean_claim

                if item.document_location and item.document_location.ocr_status in {
                    "low_confidence_or_scanned",
                    "scanned_low_confidence",
                }:
                    ocr_uncertainty_detected = True

                dedup_key = self._dedup_key(item)
                if dedup_key in seen_keys:
                    dedup_count += 1
                    continue
                seen_keys.add(dedup_key)
                merged.append(item)

                if item.data_status in (DataTrustLevel.MOCK, DataTrustLevel.SAMPLE):
                    warn = (
                        f"{item.source_name} uses SAMPLE / MOCK synthetic data and is excluded from verified real-world conclusions."
                    )
                    if warn not in mock_warnings:
                        mock_warnings.append(warn)

        conflicts = self._detect_conflicts(merged)
        if ocr_uncertainty_detected:
            gaps.append(
                "One or more uploaded PDF pages appear scanned with low OCR confidence; extracted text may be incomplete and requires visual verification."
            )
        if injection_detected:
            gaps.append(
                "Prompt-injection-like text was detected inside an untrusted source and quarantined as quoted evidence only."
            )

        return MergedEvidence(
            records=merged,
            conflicts=conflicts,
            gaps=gaps,
            mock_warnings=mock_warnings,
            injection_detected=injection_detected,
            ocr_uncertainty_detected=ocr_uncertainty_detected,
            stats={
                "total_records": len(merged),
                "deduplicated_count": dedup_count,
                "conflict_count": len(conflicts),
                "live_count": sum(1 for r in merged if r.data_status in (DataTrustLevel.LIVE, DataTrustLevel.CACHED)),
                "uploaded_count": sum(1 for r in merged if r.data_status == DataTrustLevel.UPLOADED),
                "mock_count": sum(1 for r in merged if r.data_status in (DataTrustLevel.MOCK, DataTrustLevel.SAMPLE)),
            },
        )

    def _dedup_key(self, item: EvidenceEnvelope) -> str:
        if item.source_id:
            return f"{item.module_id}::id::{item.source_id.lower()}"
        if item.source_url:
            return f"{item.module_id}::url::{item.source_url.lower()}"
        loc = (
            f"{item.document_location.document_id}:{item.document_location.page_number}:{item.document_location.chunk_id}"
            if item.document_location
            else ""
        )
        norm_claim = re.sub(r"\s+", " ", item.claim.lower())[:100]
        return f"{item.module_id}::{loc}::{norm_claim}"

    def _detect_conflicts(self, records: list[EvidenceEnvelope]) -> list[ConflictRecord]:
        conflicts: list[ConflictRecord] = []

        # 1. Compare clinical trial statuses if multiple trials report differing outcomes/phases
        trial_recs = [r for r in records if r.module_id == "clinical_trials"]
        statuses = {
            (r.metadata.get("status") or "").upper()
            for r in trial_recs
            if r.metadata.get("status")
        }
        if "TERMINATED" in statuses and ("COMPLETED" in statuses or "RECRUITING" in statuses):
            conflicts.append(
                ConflictRecord(
                    topic="Clinical trial status divergence",
                    description="Retrieved trial records include both terminated/halted and active/completed studies.",
                    sources=[r.source_id or r.source_name for r in trial_recs[:4]],
                    possible_reasons=["Different study designs, dosing regimens, patient populations, or trial dates."],
                )
            )

        # 2. Multi-PDF / document vs literature polarity comparison
        doc_recs = [r for r in records if r.data_status == DataTrustLevel.UPLOADED]
        ext_recs = [r for r in records if r.data_status == DataTrustLevel.LIVE]

        positive_terms = ("stable", "effective", "bioequivalent", "approved", "low risk", "within specification", "no significant")
        negative_terms = ("unstable", "risk", "failed", "discontinued", "degradation", "non-bioequivalent", "warning", "adverse", "exceeds")

        def polarity(txt: str) -> str:
            low = txt.lower()
            pos = any(t in low for t in positive_terms)
            neg = any(t in low for t in negative_terms)
            if pos and not neg:
                return "favorable"
            if neg and not pos:
                return "risk_or_adverse"
            return "mixed"

        doc_files: dict[str, set[str]] = {}
        for d in doc_recs:
            fname = d.document_location.filename if d.document_location else d.source_name
            doc_files.setdefault(fname, set()).add(polarity(d.excerpt + " " + d.claim))

        if len(doc_files) >= 2:
            pols = {p for ps in doc_files.values() for p in ps if p != "mixed"}
            if "favorable" in pols and "risk_or_adverse" in pols:
                conflicts.append(
                    ConflictRecord(
                        topic="Cross-document findings differ",
                        description="Uploaded documents express differing risk/stability conclusions across files.",
                        sources=list(doc_files.keys()),
                        possible_reasons=[
                            "Different formulation excipients, test conditions (e.g., accelerated vs long-term), or batch dates."
                        ],
                    )
                )

        if doc_recs and ext_recs:
            doc_pols = {polarity(d.excerpt) for d in doc_recs}
            ext_pols = {polarity(e.excerpt) for e in ext_recs}
            if ("favorable" in doc_pols and "risk_or_adverse" in ext_pols) or (
                "risk_or_adverse" in doc_pols and "favorable" in ext_pols
            ):
                conflicts.append(
                    ConflictRecord(
                        topic="Internal document vs published literature tension",
                        description="Uploaded document findings and retrieved published literature highlight contrasting risk or efficacy signals.",
                        sources=[
                            *(d.document_location.filename for d in doc_recs[:2] if d.document_location),
                            *(e.source_id or e.source_name for e in ext_recs[:2]),
                        ],
                        possible_reasons=[
                            "Publication date lag, formulation-specific study scope, or different endpoint definitions."
                        ],
                    )
                )

        return conflicts
