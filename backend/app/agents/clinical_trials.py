"""Clinical Trials Agent backed by a ClinicalTrials.gov v2 source adapter."""

from __future__ import annotations

import uuid
from typing import Any, Protocol
import httpx

from ..models import AgentResponse, AgentStatus, DataTrustLevel, EvidenceEnvelope, utc_now_iso
from .base import AgentContext, SpecialistAgent


class ClinicalTrialsAdapter(Protocol):
    async def search_studies(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        ...


class ClinicalTrialsGovV2Adapter:
    """Live ClinicalTrials.gov REST v2 adapter."""

    BASE_URL = "https://clinicaltrials.gov/api/v2/studies"

    async def search_studies(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                self.BASE_URL,
                params={"query.intr": term, "pageSize": limit, "format": "json"},
            )
            resp.raise_for_status()
            payload = resp.json()
            if not payload.get("studies"):
                resp = await client.get(
                    self.BASE_URL,
                    params={"query.term": term, "pageSize": limit, "format": "json"},
                )
                resp.raise_for_status()
                payload = resp.json()

        studies: list[dict[str, Any]] = []
        for s in payload.get("studies", []):
            proto = s.get("protocolSection", {})
            ident = proto.get("identificationModule", {})
            status_mod = proto.get("statusModule", {})
            design = proto.get("designModule", {})
            cond_mod = proto.get("conditionsModule", {})
            arms_mod = proto.get("armsInterventionsModule", {})
            sponsor_mod = proto.get("sponsorCollaboratorsModule", {})
            outcome_mod = proto.get("outcomesModule", {})
            contacts_mod = proto.get("contactsLocationsModule", {})

            nct_id = ident.get("nctId", "")
            title = ident.get("briefTitle") or ident.get("officialTitle") or "Untitled Clinical Study"
            overall_status = status_mod.get("overallStatus", "UNKNOWN")
            phases = design.get("phases") or []
            conditions = cond_mod.get("conditions") or []
            interventions = [i.get("name", "") for i in arms_mod.get("interventions", []) if i.get("name")]
            sponsor = sponsor_mod.get("leadSponsor", {}).get("name", "Unspecified sponsor")
            start_date = status_mod.get("startDateStruct", {}).get("date")
            last_update = status_mod.get("lastUpdatePostDateStruct", {}).get("date")
            primary_outcomes = [o.get("measure", "") for o in outcome_mod.get("primaryOutcomes", [])[:2]]
            countries = sorted(
                {loc.get("country", "") for loc in contacts_mod.get("locations", []) if loc.get("country")}
            )[:5]

            studies.append(
                {
                    "nct_id": nct_id,
                    "title": title,
                    "status": overall_status,
                    "phases": phases,
                    "study_type": design.get("studyType", "INTERVENTIONAL"),
                    "conditions": conditions[:4],
                    "interventions": interventions[:4],
                    "sponsor": sponsor,
                    "start_date": start_date,
                    "last_update_date": last_update,
                    "primary_endpoints": primary_outcomes,
                    "locations": countries,
                    "url": f"https://clinicaltrials.gov/study/{nct_id}" if nct_id else None,
                }
            )
        return studies


class ClinicalTrialsAgent(SpecialistAgent):
    agent_name = "Clinical Trials Agent"
    module_id = "clinical_trials"
    is_mock = False

    def __init__(self, adapter: ClinicalTrialsAdapter | None = None) -> None:
        self.adapter = adapter or ClinicalTrialsGovV2Adapter()

    async def run(self, ctx: AgentContext) -> AgentResponse:
        now = utc_now_iso()
        search_term = ctx.compound_name or ctx.query
        if not ctx.enable_live_external:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=search_term,
                executed_at=now,
                limitations=["Live external ClinicalTrials.gov queries are disabled in configuration."],
                error_details="External live queries disabled.",
            )

        try:
            records = await self.adapter.search_studies(search_term, limit=5)
        except Exception as exc:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=search_term,
                executed_at=now,
                limitations=["ClinicalTrials.gov API could not be reached or returned an error."],
                error_details=str(exc),
            )

        snippets: list[EvidenceEnvelope] = []
        for rec in records:
            phase_str = ", ".join(rec.get("phases") or []) or "Phase N/A"
            cond_str = ", ".join(rec.get("conditions") or []) or "Unspecified condition"
            endpoints = "; ".join(rec.get("primary_endpoints") or []) or "Primary endpoint not listed in summary"
            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-ct-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="clinical_trial",
                    source_name=f"ClinicalTrials.gov ({rec['nct_id']})",
                    provider="ClinicalTrials.gov API v2",
                    source_url=rec.get("url"),
                    source_id=rec.get("nct_id"),
                    retrieved_at=now,
                    published_at=rec.get("last_update_date") or rec.get("start_date"),
                    claim=f"{rec['nct_id']}: {rec['title']} — {phase_str}, status {rec['status']}.",
                    excerpt=(
                        f"Study Type: {rec.get('study_type')}. Sponsor: {rec.get('sponsor')}. "
                        f"Conditions: {cond_str}. Endpoints: {endpoints}."
                    ),
                    data_status=DataTrustLevel.LIVE,
                    limitations="Trial registry summary only; registry completion/status does not alone establish regulatory efficacy.",
                    confidence=0.9,
                    metadata=rec,
                )
            )

        return AgentResponse(
            agent_name=self.agent_name,
            module_id=self.module_id,
            status=AgentStatus.COMPLETED,
            query=search_term,
            executed_at=now,
            source_records=records,
            evidence_snippets=snippets,
            provenance={"provider": "ClinicalTrials.gov API v2", "data_status": "live"},
            limitations=["Top 5 matching studies returned; inspect full registry record for protocol exclusions."],
        )
