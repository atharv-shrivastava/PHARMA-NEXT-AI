"""PubMed / Literature Agent backed by NCBI E-utilities adapter."""

from __future__ import annotations

import uuid
from typing import Any, Protocol
import httpx

from ..models import AgentResponse, AgentStatus, DataTrustLevel, EvidenceEnvelope, utc_now_iso
from .base import AgentContext, SpecialistAgent


class PubMedAdapter(Protocol):
    async def search_articles(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        ...


class NcbiPubMedAdapter:
    """Live NCBI E-utilities PubMed adapter."""

    ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    ESUMMARY_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"

    def __init__(self, email: str = "pharmanex-research@example.org") -> None:
        self.email = email

    async def search_articles(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=8.0) as client:
            esearch = await client.get(
                self.ESEARCH_URL,
                params={
                    "db": "pubmed",
                    "term": term,
                    "retmax": limit,
                    "sort": "relevance",
                    "retmode": "json",
                    "email": self.email,
                },
            )
            esearch.raise_for_status()
            id_list = esearch.json().get("esearchresult", {}).get("idlist", [])
            if not id_list:
                return []

            esummary = await client.get(
                self.ESUMMARY_URL,
                params={
                    "db": "pubmed",
                    "id": ",".join(id_list),
                    "retmode": "json",
                    "email": self.email,
                },
            )
            esummary.raise_for_status()
            result_map = esummary.json().get("result", {})

        articles: list[dict[str, Any]] = []
        for pmid in id_list:
            item = result_map.get(pmid)
            if not item or not isinstance(item, dict):
                continue
            authors = [a.get("name", "") for a in item.get("authors", [])[:4] if a.get("name")]
            pub_types = item.get("pubtype") or ["Journal Article"]
            doi = None
            for aid in item.get("articleids", []):
                if aid.get("idtype") == "doi":
                    doi = aid.get("value")
                    break
            articles.append(
                {
                    "pmid": str(pmid),
                    "doi": doi,
                    "title": item.get("title", "Untitled Publication").rstrip("."),
                    "authors": authors,
                    "journal": item.get("fulljournalname") or item.get("source") or "PubMed Indexed Journal",
                    "pub_date": item.get("pubdate") or "Date unspecified",
                    "publication_type": ", ".join(pub_types[:3]),
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                }
            )
        return articles


class PubMedAgent(SpecialistAgent):
    agent_name = "PubMed / Literature Agent"
    module_id = "research"
    is_mock = False

    def __init__(
        self,
        adapter: PubMedAdapter | None = None,
        email: str = "pharmanex-research@example.org",
        provider_hub: Any = None,
    ) -> None:
        self.adapter = adapter or NcbiPubMedAdapter(email=email)
        self.provider_hub = provider_hub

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
                limitations=["Live external PubMed queries are disabled in configuration."],
                error_details="External live queries disabled.",
            )

        try:
            articles = await self.adapter.search_articles(search_term, limit=5)
        except Exception as exc:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=search_term,
                executed_at=now,
                limitations=["NCBI PubMed E-utilities API could not be reached or rate-limited the request."],
                error_details=str(exc),
            )

        snippets: list[EvidenceEnvelope] = []
        for art in articles:
            author_str = ", ".join(art.get("authors") or []) or "Authors unspecified"
            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-pm-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="publication",
                    source_name=f"PubMed PMID:{art['pmid']}",
                    provider="NCBI PubMed E-utilities",
                    source_url=art.get("url"),
                    source_id=f"PMID:{art['pmid']}",
                    retrieved_at=now,
                    published_at=art.get("pub_date"),
                    claim=f"{art['title']} ({art['journal']}, {art['pub_date']}).",
                    excerpt=(
                        f"Authors: {author_str}. Publication Type: {art.get('publication_type')}. "
                        f"DOI: {art.get('doi') or 'N/A'}."
                    ),
                    data_status=DataTrustLevel.LIVE,
                    limitations="Metadata and citation summary retrieved via E-utilities; verify full text for experimental methods and effect sizes.",
                    confidence=0.88,
                    metadata=art,
                )
            )

        # Supplement with Europe PMC, OpenAlex & NIH RePORTER when provider_hub is attached (dedup by PMID/DOI)
        if self.provider_hub is not None:
            seen_ids = {f"PMID:{a['pmid']}" for a in articles if a.get("pmid")}
            seen_dois = {a["doi"].lower() for a in articles if a.get("doi")}
            try:
                epmc = await self.provider_hub.europepmc.search_literature(search_term, limit=3)
                for e in epmc:
                    pmid_key = f"PMID:{e['pmid']}" if e.get("pmid") else None
                    doi_key = e["doi"].lower() if e.get("doi") else None
                    if (pmid_key and pmid_key in seen_ids) or (doi_key and doi_key in seen_dois):
                        continue
                    if pmid_key:
                        seen_ids.add(pmid_key)
                    if doi_key:
                        seen_dois.add(doi_key)
                    snippets.append(
                        EvidenceEnvelope(
                            evidence_id=f"ev-epmc-{uuid.uuid4().hex[:8]}",
                            agent_name=self.agent_name,
                            module_id=self.module_id,
                            source_type="publication",
                            source_name=f"Europe PMC ({e['id']})",
                            provider="Europe PMC REST API",
                            source_url=e.get("url"),
                            source_id=e.get("pmcid") or e.get("id"),
                            retrieved_at=now,
                            published_at=str(e.get("pub_date")),
                            claim=f"{e['title']} ({e['journal']}, {e['pub_date']}).",
                            excerpt=e.get("abstract") or f"Authors: {e['authors']}. Open Access: {e['is_open_access']}.",
                            data_status=DataTrustLevel.LIVE,
                            limitations="Abstract/metadata from Europe PMC; verify full-text licence before reuse.",
                            confidence=0.86,
                            metadata=e,
                        )
                    )
            except Exception:
                pass

            try:
                nih_list = await self.provider_hub.nih_reporter.search_projects(search_term, limit=2)
                for p in nih_list:
                    snippets.append(
                        EvidenceEnvelope(
                            evidence_id=f"ev-nih-{uuid.uuid4().hex[:8]}",
                            agent_name=self.agent_name,
                            module_id=self.module_id,
                            source_type="funding_grant",
                            source_name=f"NIH RePORTER ({p['project_num']})",
                            provider="NIH RePORTER v2",
                            source_url=p.get("url"),
                            source_id=p.get("project_num"),
                            retrieved_at=now,
                            published_at=f"FY{p.get('fiscal_year')}" if p.get("fiscal_year") else None,
                            claim=f"NIH Funded Project {p['project_num']}: {p['title']}",
                            excerpt=f"Organization: {p['organization']}. Fiscal Year: {p.get('fiscal_year')}.",
                            data_status=DataTrustLevel.LIVE,
                            limitations="Research grant funding record; does not establish clinical efficacy.",
                            confidence=0.82,
                            metadata=p,
                        )
                    )
            except Exception:
                pass

        return AgentResponse(
            agent_name=self.agent_name,
            module_id=self.module_id,
            status=AgentStatus.COMPLETED,
            query=search_term,
            executed_at=now,
            source_records=articles,
            evidence_snippets=snippets,
            provenance={"provider": "NCBI PubMed E-utilities", "data_status": "live"},
            limitations=["Relevance-ranked top 5 PubMed records; full-text screening required for systematic review."],
        )
