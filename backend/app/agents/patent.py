"""Patent Intelligence Agent backed by live Europe PMC Patents REST API."""

from __future__ import annotations

import base64
import os
import uuid
from typing import Any, Protocol
import httpx

from ..models import AgentResponse, AgentStatus, DataTrustLevel, EvidenceEnvelope, utc_now_iso
from .base import AgentContext, SpecialistAgent


class PatentSourceAdapter(Protocol):
    is_mock: bool

    async def search_patents(self, term: str) -> list[dict[str, Any]]:
        ...


class EuropePmcPatentAdapter:
    """Live Europe PMC Patents REST API adapter (free, unauthenticated)."""

    is_mock = False
    BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

    async def search_patents(self, term: str) -> list[dict[str, Any]]:
        params = {
            "query": f"SRC:PAT {term}",
            "format": "json",
            "pageSize": 5,
            "resultType": "core",
        }
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(self.BASE_URL, params=params)
            resp.raise_for_status()
            results = resp.json().get("resultList", {}).get("result", [])

        patents: list[dict[str, Any]] = []
        for item in results:
            pat_id = item.get("id") or item.get("pmid") or "PAT-UNKNOWN"
            patents.append(
                {
                    "publication_number": pat_id,
                    "title": item.get("title", "Untitled Patent"),
                    "applicant": item.get("authorString") or "Applicant/Inventor unspecified",
                    "jurisdiction": pat_id[:2] if len(pat_id) >= 2 and pat_id[:2].isalpha() else "Global",
                    "publication_date": item.get("firstPublicationDate") or item.get("pubYear") or "Date unspecified",
                    "legal_status": "Publication record (verify legal/grant status at patent office)",
                    "url": f"https://europepmc.org/article/PAT/{pat_id}",
                }
            )
        return patents


class EpoOpsPatentAdapter:
    """Official EPO Open Patent Services (OPS) OAuth 2.0 adapter with Europe PMC fallback."""

    is_mock = False
    TOKEN_URL = "https://ops.epo.org/3.2/auth/accesstoken"
    SEARCH_URL = "https://ops.epo.org/3.2/rest-services/published-data/search"

    def __init__(self, key: str | None = None, secret: str | None = None) -> None:
        self.key = key or os.getenv("PHARMANEX_EPO_OPS_CONSUMER_KEY")
        self.secret = secret or os.getenv("PHARMANEX_EPO_OPS_CONSUMER_SECRET")
        self.fallback = EuropePmcPatentAdapter()

    async def search_patents(self, term: str) -> list[dict[str, Any]]:
        if not (self.key and self.secret):
            return await self.fallback.search_patents(term)

        creds = base64.b64encode(f"{self.key}:{self.secret}".encode("utf-8")).decode("ascii")
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                tok_resp = await client.post(
                    self.TOKEN_URL,
                    headers={"Authorization": f"Basic {creds}", "Content-Type": "application/x-www-form-urlencoded"},
                    data={"grant_type": "client_credentials"},
                )
                tok_resp.raise_for_status()
                access_token = tok_resp.json().get("access_token")
                if not access_token:
                    return await self.fallback.search_patents(term)

                search_resp = await client.get(
                    self.SEARCH_URL,
                    headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
                    params={"q": f'ta="{term}"', "Range": "1-5"},
                )
                search_resp.raise_for_status()
                data = search_resp.json()
                pubs = (
                    data.get("ops:world-patent-data", {})
                    .get("ops:biblio-search", {})
                    .get("ops:search-result", {})
                    .get("ops:publication-reference", [])
                )
                if isinstance(pubs, dict):
                    pubs = [pubs]
                patents: list[dict[str, Any]] = []
                for p in pubs[:5]:
                    doc_id = p.get("document-id", {})
                    if isinstance(doc_id, list):
                        doc_id = doc_id[0]
                    country = doc_id.get("country", {}).get("$", "EP")
                    num = doc_id.get("doc-number", {}).get("$", "")
                    kind = doc_id.get("kind", {}).get("$", "")
                    pub_num = f"{country}{num}{kind}"
                    patents.append(
                        {
                            "publication_number": pub_num,
                            "title": f"EPO OPS Patent {pub_num} ({term})",
                            "applicant": "See EPO Register",
                            "jurisdiction": country,
                            "publication_date": doc_id.get("date", {}).get("$", "Date unspecified"),
                            "legal_status": "Published reference (query EPO INPADOC legal endpoint for grant/expiry)",
                            "url": f"https://worldwide.espacenet.com/patent/search?q={pub_num}",
                        }
                    )
                return patents or await self.fallback.search_patents(term)
        except Exception:
            return await self.fallback.search_patents(term)


class PatentMockAgent(SpecialistAgent):
    """Live Patent Intelligence Agent (kept class alias for compatibility)."""

    agent_name = "Patent Intelligence Agent"
    module_id = "patents"
    is_mock = False

    def __init__(self, adapter: PatentSourceAdapter | None = None) -> None:
        self.adapter = adapter or EpoOpsPatentAdapter()

    async def run(self, ctx: AgentContext) -> AgentResponse:
        now = utc_now_iso()
        term = ctx.compound_name or ctx.query
        if not ctx.enable_live_external:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=term,
                executed_at=now,
                limitations=["Live external patent queries are disabled in configuration."],
                error_details="External live queries disabled.",
            )

        try:
            records = await self.adapter.search_patents(term)
        except Exception as exc:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=term,
                executed_at=now,
                limitations=["Europe PMC Patents API could not be reached or returned an error."],
                error_details=str(exc),
            )

        snippets: list[EvidenceEnvelope] = []
        for rec in records:
            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-pat-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="patent",
                    source_name=f"Europe PMC Patent ({rec['publication_number']})",
                    provider="Europe PMC Patents API",
                    source_url=rec.get("url"),
                    source_id=rec["publication_number"],
                    retrieved_at=now,
                    published_at=str(rec.get("publication_date")),
                    claim=f"{rec['publication_number']}: {rec['title']}",
                    excerpt=f"Inventors/Applicants: {rec['applicant']} | Jurisdiction: {rec['jurisdiction']}.",
                    data_status=DataTrustLevel.LIVE,
                    limitations="Patent bibliographic record from Europe PMC; consult legal counsel for freedom-to-operate (FTO) claims analysis.",
                    confidence=0.85,
                    metadata=rec,
                )
            )

        return AgentResponse(
            agent_name=self.agent_name,
            module_id=self.module_id,
            status=AgentStatus.COMPLETED,
            query=term,
            executed_at=now,
            source_records=records,
            evidence_snippets=snippets,
            provenance={"provider": "Europe PMC Patents API", "data_status": "live", "is_mock": False},
            limitations=["Top 5 matching patent records returned; full legal claim scope requires patent office review."],
        )
