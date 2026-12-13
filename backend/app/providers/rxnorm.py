"""NLM RxNorm & RxClass provider for drug identity normalization."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class RxNormProvider(BaseProvider):
    provider_id = "rxnorm"
    provider_name = "NLM RxNorm & RxClass API"
    category = "Drug Identity & Normalization"
    endpoint = "https://rxnav.nlm.nih.gov/REST/"
    min_interval_seconds = 0.06  # Respect NLM <=20 req/sec limit
    attribution = "This product uses publicly available data courtesy of the U.S. National Library of Medicine (NLM), National Institutes of Health, Department of Health and Human Services."

    async def normalize_drug(self, term: str) -> dict[str, Any] | None:
        data = await self.request_json(
            "GET",
            "https://rxnav.nlm.nih.gov/REST/rxcui.json",
            params={"name": term, "search": 1},
            cache_key=f"rxnorm:rxcui:{term.lower()}",
        )
        if not data:
            return None
        ids = data.get("idGroup", {}).get("rxnormId", [])
        if not ids:
            return None
        rxcui = ids[0]

        props_data = await self.request_json(
            "GET",
            f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/properties.json",
            cache_key=f"rxnorm:props:{rxcui}",
        )
        props = (props_data or {}).get("properties", {})

        classes_data = await self.request_json(
            "GET",
            "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json",
            params={"rxcui": rxcui},
            cache_key=f"rxnorm:class:{rxcui}",
        )
        drug_classes: list[str] = []
        for entry in (classes_data or {}).get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", [])[:6]:
            cname = entry.get("rxclassMinConceptItem", {}).get("className")
            if cname and cname not in drug_classes:
                drug_classes.append(cname)

        return {
            "rxcui": rxcui,
            "name": props.get("name") or term,
            "tty": props.get("tty"),
            "synonym": props.get("synonym"),
            "drug_classes": drug_classes,
            "url": f"https://mor.nlm.nih.gov/RxNav/search?searchBy=RXCUI&searchTerm={rxcui}",
            "attribution": self.attribution,
        }
