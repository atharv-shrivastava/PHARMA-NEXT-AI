"""ChEMBL REST API provider for bioactivity, mechanisms & indications."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class ChEMBLProvider(BaseProvider):
    provider_id = "chembl"
    provider_name = "EMBL-EBI ChEMBL API"
    category = "Bioactivity & Pharmacology"
    endpoint = "https://www.ebi.ac.uk/chembl/api/data/"
    min_interval_seconds = 0.15
    attribution = "EMBL-EBI ChEMBL Database. In-vitro assay values do not establish clinical efficacy."

    async def get_compound_bioactivity(self, term: str) -> dict[str, Any] | None:
        search = await self.request_json(
            "GET",
            "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json",
            params={"q": term, "limit": 1},
            cache_key=f"chembl:search:{term.lower()}",
        )
        mols = (search or {}).get("molecules", [])
        if not mols:
            return None
        mol = mols[0]
        chembl_id = mol.get("molecule_chembl_id")
        if not chembl_id:
            return None

        mech_data = await self.request_json(
            "GET",
            "https://www.ebi.ac.uk/chembl/api/data/mechanism.json",
            params={"molecule_chembl_id": chembl_id, "limit": 5},
            cache_key=f"chembl:mech:{chembl_id}",
        )
        mechanisms = [
            {
                "mechanism_of_action": m.get("mechanism_of_action"),
                "action_type": m.get("action_type"),
                "target_chembl_id": m.get("target_chembl_id"),
            }
            for m in (mech_data or {}).get("mechanisms", [])
        ]

        act_data = await self.request_json(
            "GET",
            "https://www.ebi.ac.uk/chembl/api/data/activity.json",
            params={"molecule_chembl_id": chembl_id, "limit": 6},
            cache_key=f"chembl:act:{chembl_id}",
        )
        activities = [
            {
                "assay_chembl_id": a.get("assay_chembl_id"),
                "assay_type": a.get("assay_type"),
                "standard_type": a.get("standard_type"),
                "standard_value": a.get("standard_value"),
                "standard_units": a.get("standard_units"),
                "target_pref_name": a.get("target_pref_name"),
                "target_organism": a.get("target_organism"),
                "assay_description": (a.get("assay_description") or "")[:180],
            }
            for a in (act_data or {}).get("activities", [])
            if a.get("standard_type") and a.get("standard_value")
        ]

        return {
            "chembl_id": chembl_id,
            "pref_name": mol.get("pref_name") or term,
            "max_phase": mol.get("max_phase"),
            "molecule_type": mol.get("molecule_type"),
            "mechanisms": mechanisms,
            "activities": activities[:5],
            "url": f"https://www.ebi.ac.uk/chembl/compound_report_card/{chembl_id}/",
        }
