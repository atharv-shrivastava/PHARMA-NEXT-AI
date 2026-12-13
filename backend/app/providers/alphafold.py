"""AlphaFold Protein Structure Database provider (computational predictions)."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class AlphaFoldProvider(BaseProvider):
    provider_id = "alphafold"
    provider_name = "AlphaFold Protein Structure Database (Predicted)"
    category = "Protein & Target Intelligence"
    endpoint = "https://alphafold.ebi.ac.uk/api/prediction/"
    min_interval_seconds = 0.25
    attribution = "AlphaFold DB structures are computational predictions, NOT experimentally resolved structures."

    async def get_prediction(self, uniprot_accession: str) -> dict[str, Any] | None:
        data = await self.request_json(
            "GET",
            f"https://alphafold.ebi.ac.uk/api/prediction/{uniprot_accession}",
            cache_key=f"alphafold:{uniprot_accession}",
        )
        if not data or not isinstance(data, list):
            return None
        entry = data[0]
        return {
            "entry_id": entry.get("entryId"),
            "uniprot_accession": uniprot_accession,
            "gene": entry.get("gene"),
            "organism": entry.get("organismScientificName"),
            "model_version": entry.get("latestVersion"),
            "global_metric_value": entry.get("globalMetricValue"),
            "is_computational_prediction": True,
            "pdb_url": entry.get("pdbUrl"),
            "cif_url": entry.get("cifUrl"),
            "url": f"https://alphafold.ebi.ac.uk/entry/{uniprot_accession}",
        }
