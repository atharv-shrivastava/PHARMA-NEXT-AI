"""Trade / Supply Intelligence Agent backed by live OpenFDA NDC Directory API."""

from __future__ import annotations

import uuid
from typing import Any, Protocol
import httpx

from ..models import AgentResponse, AgentStatus, DataTrustLevel, EvidenceEnvelope, utc_now_iso
from .base import AgentContext, SpecialistAgent


class TradeSourceAdapter(Protocol):
    is_mock: bool

    async def get_trade_signals(self, term: str) -> list[dict[str, Any]]:
        ...


_COMPOUND_HS_MAP: dict[str, tuple[str, str, bool]] = {
    "metformin": ("292529", "Imines and their derivatives (broad HS-6 chemical basket)", True),
    "aspirin": ("291822", "O-Acetylsalicylic acid, its salts and esters", False),
    "ibuprofen": ("291639", "Aromatic monocarboxylic acids (broad HS-6 basket)", True),
    "acetaminophen": ("292429", "Cyclic amides and derivatives (broad HS-6 basket)", True),
    "paracetamol": ("292429", "Cyclic amides and derivatives (broad HS-6 basket)", True),
    "atorvastatin": ("293399", "Heterocyclic compounds with nitrogen hetero-atom(s) (broad basket)", True),
}


def resolve_hs_code(term: str) -> tuple[str, str, bool]:
    low = term.lower()
    for key, val in _COMPOUND_HS_MAP.items():
        if key in low:
            return val
    return ("300490", "Medicaments in measured doses (broad pharmaceutical basket)", True)


class OpenFdaNdcAdapter:
    """Live OpenFDA NDC Directory + UN Comtrade HS-code trade signal adapter."""

    is_mock = False
    BASE_URL = "https://api.fda.gov/drug/ndc.json"
    COMTRADE_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"

    async def get_trade_signals(self, term: str) -> list[dict[str, Any]]:
        clean = term.replace('"', "").strip()
        records: list[dict[str, Any]] = []
        hs_code, hs_desc, hs_uncertain = resolve_hs_code(clean)

        async with httpx.AsyncClient(timeout=8.0) as client:
            # 1. OpenFDA NDC Directory
            resp = await client.get(
                self.BASE_URL,
                params={"search": f'generic_name:"{clean}" OR brand_name:"{clean}"', "limit": 4},
            )
            if resp.status_code == 200:
                for item in resp.json().get("results", []):
                    ndc = item.get("product_ndc", "NDC-UNKNOWN")
                    labeler = item.get("labeler_name", "Labeler unspecified")
                    dosage = item.get("dosage_form", "N/A")
                    route = ", ".join(item.get("route") or ["N/A"])
                    pkg = item.get("packaging", [{}])
                    pkg_desc = pkg[0].get("description", "Packaging N/A") if pkg else "Packaging N/A"
                    records.append(
                        {
                            "record_id": ndc,
                            "labeler_name": labeler,
                            "dosage_form": dosage,
                            "route": route,
                            "packaging": pkg_desc,
                            "hs_code": hs_code,
                            "hs_uncertain": hs_uncertain,
                            "url": "https://open.fda.gov/apis/drug/ndc/",
                        }
                    )

            # 2. UN Comtrade Public Preview HS Trade Flow (2023/2024 annual)
            try:
                ct_resp = await client.get(
                    self.COMTRADE_URL,
                    params={
                        "cmdCode": hs_code,
                        "period": "2023",
                        "flowCode": "M,X",
                        "partnerCode": "0",
                        "maxRecords": 3,
                    },
                )
                if ct_resp.status_code == 200:
                    for row in ct_resp.json().get("data", [])[:2]:
                        reporter = row.get("reporterDesc") or f"Reporter {row.get('reporterCode', 'N/A')}"
                        flow = "Export" if str(row.get("flowCode")) == "X" else "Import"
                        val = row.get("primaryValue")
                        records.append(
                            {
                                "record_id": f"COMTRADE-{hs_code}-{row.get('reporterCode', '0')}-{row.get('flowCode', 'M')}",
                                "labeler_name": f"UN Comtrade HS {hs_code} ({reporter} — {flow})",
                                "dosage_form": hs_desc,
                                "route": f"Period {row.get('period', '2023')}",
                                "packaging": f"Trade Value: ${val:,.0f} USD" if isinstance(val, (int, float)) else "Trade Value N/A",
                                "hs_code": hs_code,
                                "hs_uncertain": hs_uncertain,
                                "url": "https://comtradeplus.un.org/",
                            }
                        )
            except Exception:
                pass

        return records


class EximMockAgent(SpecialistAgent):
    """Live Supply & Manufacturer Directory Agent (OpenFDA NDC)."""

    agent_name = "Supply & Manufacturer Agent"
    module_id = "supply_chain"
    is_mock = False

    def __init__(self, adapter: TradeSourceAdapter | None = None) -> None:
        self.adapter = adapter or OpenFdaNdcAdapter()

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
                limitations=["Live external OpenFDA NDC queries are disabled in configuration."],
                error_details="External live queries disabled.",
            )

        try:
            records = await self.adapter.get_trade_signals(term)
        except Exception as exc:
            return AgentResponse(
                agent_name=self.agent_name,
                module_id=self.module_id,
                status=AgentStatus.UNAVAILABLE,
                query=term,
                executed_at=now,
                limitations=["OpenFDA NDC API could not be reached or returned an error."],
                error_details=str(exc),
            )

        snippets: list[EvidenceEnvelope] = []
        for rec in records:
            snippets.append(
                EvidenceEnvelope(
                    evidence_id=f"ev-ndc-{uuid.uuid4().hex[:8]}",
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    source_type="supply_chain",
                    source_name=f"OpenFDA NDC ({rec['record_id']})",
                    provider="OpenFDA NDC Directory API",
                    source_url=rec.get("url"),
                    source_id=rec["record_id"],
                    retrieved_at=now,
                    published_at="FDA NDC Live",
                    claim=f"NDC {rec['record_id']} — Labeler: {rec['labeler_name']} ({rec['dosage_form']}, {rec['route']}).",
                    excerpt=f"Packaging: {rec['packaging']}.",
                    data_status=DataTrustLevel.LIVE,
                    limitations="Live FDA NDC manufacturer/packaging directory; customs import/export tonnage requires licensed trade datasets.",
                    confidence=0.87,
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
            provenance={"provider": "OpenFDA NDC Directory API", "data_status": "live", "is_mock": False},
            limitations=["Shows live FDA-registered labelers & packaging; cross-border customs volume requires licensed trade feeds."],
        )
