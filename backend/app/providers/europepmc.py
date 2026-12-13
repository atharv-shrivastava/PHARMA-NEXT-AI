"""Europe PMC REST API provider for scientific literature & open-access metadata."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class EuropePmcProvider(BaseProvider):
    provider_id = "europepmc"
    provider_name = "Europe PMC Literature API"
    category = "Scientific Literature"
    endpoint = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    min_interval_seconds = 0.2
    attribution = "EMBL-EBI Europe PMC."

    async def search_literature(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        data = await self.request_json(
            "GET",
            self.endpoint,
            params={"query": term, "format": "json", "pageSize": limit, "resultType": "core"},
            cache_key=f"europepmc:lit:{term.lower()}:{limit}",
        )
        results = (data or {}).get("resultList", {}).get("result", [])
        records: list[dict[str, Any]] = []
        for r in results[:limit]:
            pmid = r.get("pmid")
            pmcid = r.get("pmcid")
            doi = r.get("doi")
            records.append(
                {
                    "id": r.get("id"),
                    "pmid": str(pmid) if pmid else None,
                    "pmcid": pmcid,
                    "doi": doi,
                    "title": r.get("title", "Untitled").rstrip("."),
                    "authors": r.get("authorString", "Authors unspecified"),
                    "journal": r.get("journalTitle") or r.get("source") or "Europe PMC",
                    "pub_date": r.get("firstPublicationDate") or r.get("pubYear") or "Date unspecified",
                    "is_open_access": r.get("isOpenAccess") == "Y",
                    "abstract": (r.get("abstractText") or "")[:400],
                    "url": f"https://europepmc.org/article/{r.get('source', 'MED')}/{r.get('id')}",
                }
            )
        return records
