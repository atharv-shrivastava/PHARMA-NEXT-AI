"""UniProt REST API provider for protein target annotations."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class UniProtProvider(BaseProvider):
    provider_id = "uniprot"
    provider_name = "UniProtKB REST API"
    category = "Protein & Target Intelligence"
    endpoint = "https://rest.uniprot.org/uniprotkb/search"
    min_interval_seconds = 0.2
    attribution = "UniProt Consortium. Protein annotations do not alone establish therapeutic mechanisms."

    async def lookup_gene_protein(self, gene_symbol: str) -> dict[str, Any] | None:
        data = await self.request_json(
            "GET",
            self.endpoint,
            params={
                "query": f"gene_exact:{gene_symbol} AND organism_id:9606 AND reviewed:true",
                "format": "json",
                "size": 1,
            },
            cache_key=f"uniprot:gene:{gene_symbol.upper()}",
        )
        results = (data or {}).get("results", [])
        if not results:
            return None
        entry = results[0]
        acc = entry.get("primaryAccession")
        pname = (
            entry.get("proteinDescription", {})
            .get("recommendedName", {})
            .get("fullName", {})
            .get("value")
        )
        func_texts: list[str] = []
        for c in entry.get("comments", []):
            if c.get("commentType") == "FUNCTION":
                for t in c.get("texts", []):
                    func_texts.append(t.get("value", ""))
        return {
            "accession": acc,
            "gene_symbol": gene_symbol,
            "protein_name": pname or gene_symbol,
            "organism": entry.get("organism", {}).get("scientificName", "Homo sapiens"),
            "function_summary": (func_texts[0] if func_texts else "")[:320],
            "url": f"https://www.uniprot.org/uniprotkb/{acc}/entry" if acc else None,
        }
