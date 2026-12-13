"""Market Intelligence Agent backed by live OpenFDA Drugs@FDA API."""

from __future__ import annotations

import uuid
from typing import Any, Protocol
import httpx

from ..models import AgentResponse, AgentStatus, DataTrustLevel, EvidenceEnvelope, utc_now_iso
from .base import AgentContext, SpecialistAgent


class MarketSourceAdapter(Protocol):
    is_mock: bool

    async def get_market_signals(self, term: str) -> list[dict[str, Any]]:
        ...


class OpenFdaMarketAdapter:
    """Live OpenFDA Drugs@FDA adapter for approved products, sponsors & marketing status."""

    is_mock = False
    BASE_URL = "https://api.fda.gov/drug/drugsfda.json"

    async def get_market_signals(self, term: str) -> list[dict[str, Any]]:
        clean = term.replace('"', "").strip()
        params = {
            "search": f'openfda.generic_name:"{clean}" OR openfda.brand_name:"{clean}"',
            "limit": 5,
        }
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(self.BASE_URL, params=params)
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            results = resp.json().get("results", [])

        records: list[dict[str, Any]] = []
        for item in results:
            app_num = item.get("application_number", "FDA-APP")
            sponsor = item.get("sponsor_name", "Sponsor unspecified")
            products = item.get("products", [])
            prod = products[0] if products else {}
            brand = prod.get("brand_name") or clean
            dosage = prod.get("dosage_form") or "Dosage form N/A"
            status = prod.get("marketing_status") or "Status N/A"
            records.append(
                {
                    "record_id": app_num,
                    "brand_name": brand,
                    "sponsor": sponsor,
                    "dosage_form": dosage,
                    "marketing_status": status,
                    "geography": "United States (FDA)",
                    "url": f"https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo={app_num.replace('NDA', '').replace('ANDA', '').replace('BLA', '')}",
                }
            )
        return records


class IqviaMockAgent(SpecialistAgent):
    """Live Market & Regulatory Product Agent (OpenFDA Drugs@FDA)."""

    agent_name = "Market & Approved Products Agent"
    module_id = "market"
    is_mock = False

    def __init__(self, adapter: MarketSourceAdapter | None = None) -> None:
        self.adapter = adapter or OpenFdaMarketAdapter()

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
                limitations=["Live external OpenFDA queries are disabled in configuration."],
                error_details="External live queries disabled.",
            )

        try:
            records = await self.adapter.get_market_signals(term)
        except Exception as exc:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=term,
                executed_at=now,
                limitations=["OpenFDA Drugs@FDA API could not be reached or returned an error."],
                error_details=str(exc),
            )

        snippets: list[EvidenceEnvelope] = []
        for rec in records:
            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-mkt-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="market",
                    source_name=f"OpenFDA Drugs@FDA ({rec['record_id']})",
                    provider="OpenFDA Drugs@FDA API",
                    source_url=rec.get("url"),
                    source_id=rec["record_id"],
                    retrieved_at=now,
                    published_at="FDA Registry Live",
                    claim=f"{rec['brand_name']} ({rec['record_id']}) — {rec['sponsor']} | {rec['dosage_form']} ({rec['marketing_status']}).",
                    excerpt=f"Geography: {rec['geography']}. Marketing Status: {rec['marketing_status']}.",
                    data_status=DataTrustLevel.LIVE,
                    limitations="FDA-approved product & marketing status; commercial dollar sales/volume require licensed IQVIA-style datasets.",
                    confidence=0.88,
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
            provenance={"provider": "OpenFDA Drugs@FDA API", "data_status": "live", "is_mock": False},
            limitations=["Shows live FDA product approvals & sponsors; commercial revenue figures require licensed market feeds."],
        )
