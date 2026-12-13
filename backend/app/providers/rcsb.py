"""RCSB Protein Data Bank (PDB) Search & Data API provider."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class RcsbPdbProvider(BaseProvider):
    provider_id = "rcsb_pdb"
    provider_name = "RCSB Protein Data Bank (Experimental 3D)"
    category = "Protein & Target Intelligence"
    endpoint = "https://search.rcsb.org/rcsbsearch/v2/query"
    min_interval_seconds = 0.25
    attribution = "RCSB PDB experimental structures."

    async def search_structures(self, term: str, limit: int = 3) -> list[dict[str, Any]]:
        query_body = {
            "query": {
                "type": "terminal",
                "service": "full_text",
                "parameters": {"value": term},
            },
            "return_type": "entry",
            "request_options": {"paginate": {"start": 0, "rows": limit}},
        }
        res = await self.request_json(
            "POST",
            self.endpoint,
            json_body=query_body,
            cache_key=f"rcsb:search:{term.lower()}:{limit}",
        )
        items = (res or {}).get("result_set", [])
        records: list[dict[str, Any]] = []
        for item in items[:limit]:
            pdb_id = item.get("identifier")
            if not pdb_id:
                continue
            detail = await self.request_json(
                "GET",
                f"https://data.rcsb.org/rest/v1/core/entry/{pdb_id}",
                cache_key=f"rcsb:entry:{pdb_id}",
            )
            title = (detail or {}).get("struct", {}).get("title", f"PDB Entry {pdb_id}")
            exptl = ((detail or {}).get("exptl") or [{}])[0].get("method", "Experimental")
            res_ang = ((detail or {}).get("rcsb_entry_info") or {}).get("resolution_combined")
            records.append(
                {
                    "pdb_id": pdb_id,
                    "title": title,
                    "experimental_method": exptl,
                    "resolution_angstrom": res_ang[0] if isinstance(res_ang, list) and res_ang else None,
                    "is_experimental": True,
                    "url": f"https://www.rcsb.org/structure/{pdb_id}",
                }
            )
        return records
