"""OpenFDA provider: FAERS adverse events, SPL labels, NDC, recalls, shortages & Drugs@FDA."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class OpenFdaProvider(BaseProvider):
    provider_id = "openfda"
    provider_name = "OpenFDA (FAERS, Labels, Recalls, Shortages, Drugs@FDA)"
    category = "Safety & Regulatory"
    endpoint = "https://api.fda.gov/drug/"
    min_interval_seconds = 0.25
    attribution = "U.S. FDA OpenFDA API. FAERS reports are spontaneous and do not establish causality or incidence."

    def __init__(self, api_key: str | None = None, enabled: bool = True) -> None:
        super().__init__(configured=True, enabled=enabled)
        self.api_key = api_key

    def _params(self, base: dict[str, Any]) -> dict[str, Any]:
        if self.api_key:
            return {**base, "api_key": self.api_key}
        return base

    async def get_safety_and_regulatory(self, term: str) -> dict[str, Any]:
        clean = term.replace('"', "").strip()
        out: dict[str, Any] = {
            "provider": "OpenFDA",
            "query": clean,
            "label": None,
            "adverse_events_summary": [],
            "recalls": [],
            "shortages": [],
            "approvals": [],
            "disclaimer": (
                "FAERS adverse-event reports are spontaneous reports; they cannot establish causality "
                "or directly provide the incidence of an adverse reaction."
            ),
        }

        # A. Drug Product Label
        try:
            lbl = await self.request_json(
                "GET",
                "https://api.fda.gov/drug/label.json",
                params=self._params({"search": f'openfda.generic_name:"{clean}" OR openfda.brand_name:"{clean}"', "limit": 1}),
                cache_key=f"openfda:label:{clean.lower()}",
            )
            if lbl and lbl.get("results"):
                r = lbl["results"][0]
                out["label"] = {
                    "set_id": r.get("set_id"),
                    "effective_time": r.get("effective_time"),
                    "indications_and_usage": (r.get("indications_and_usage") or [""])[0][:500],
                    "contraindications": (r.get("contraindications") or [""])[0][:450],
                    "warnings": ((r.get("boxed_warning") or r.get("warnings_and_cautions") or r.get("warnings") or [""])[0])[:500],
                    "adverse_reactions": (r.get("adverse_reactions") or [""])[0][:450],
                    "drug_interactions": (r.get("drug_interactions") or [""])[0][:450],
                    "clinical_pharmacology": (r.get("clinical_pharmacology") or [""])[0][:450],
                    "use_in_specific_populations": (r.get("use_in_specific_populations") or [""])[0][:400],
                    "url": f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={r.get('set_id')}" if r.get("set_id") else "https://open.fda.gov/apis/drug/label/",
                }
        except Exception:
            pass

        # B. FAERS Spontaneous Adverse Events (top reactions count)
        try:
            ev = await self.request_json(
                "GET",
                "https://api.fda.gov/drug/event.json",
                params=self._params({
                    "search": f'patient.drug.medicinalproduct:"{clean}"',
                    "count": "patient.reaction.reactionmeddrapt.exact",
                    "limit": 6,
                }),
                cache_key=f"openfda:faers:{clean.lower()}",
            )
            if ev and ev.get("results"):
                out["adverse_events_summary"] = [
                    {"reaction": x.get("term"), "spontaneous_report_count": x.get("count")}
                    for x in ev["results"][:6]
                ]
        except Exception:
            pass

        # C. Drug Recalls (Enforcement)
        try:
            rec = await self.request_json(
                "GET",
                "https://api.fda.gov/drug/enforcement.json",
                params=self._params({"search": f'product_description:"{clean}"', "limit": 3}),
                cache_key=f"openfda:recall:{clean.lower()}",
            )
            if rec and rec.get("results"):
                out["recalls"] = [
                    {
                        "recall_number": x.get("recall_number"),
                        "classification": x.get("classification"),
                        "recall_initiation_date": x.get("recall_initiation_date"),
                        "reason_for_recall": (x.get("reason_for_recall") or "")[:240],
                        "recalling_firm": x.get("recalling_firm"),
                    }
                    for x in rec["results"]
                ]
        except Exception:
            pass

        # D. Drug Shortages
        try:
            sh = await self.request_json(
                "GET",
                "https://api.fda.gov/drug/shortages.json",
                params=self._params({"search": f'generic_name:"{clean}"', "limit": 3}),
                cache_key=f"openfda:shortage:{clean.lower()}",
            )
            if sh and sh.get("results"):
                out["shortages"] = [
                    {
                        "generic_name": x.get("generic_name"),
                        "status": x.get("status"),
                        "dosage_form": x.get("dosage_form"),
                        "update_date": x.get("update_date"),
                    }
                    for x in sh["results"]
                ]
        except Exception:
            pass

        return out
