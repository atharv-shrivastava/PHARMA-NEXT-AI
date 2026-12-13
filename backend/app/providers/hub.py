"""Shared Target, Safety, Regulatory, and Literature Intelligence Hub."""

from __future__ import annotations

import asyncio
from typing import Any

from ..config import Settings
from .alphafold import AlphaFoldProvider
from .base import GLOBAL_PROVIDER_REGISTRY
from .cdsco import CdscoProvider
from .chembl import ChEMBLProvider
from .crossref import CrossrefProvider
from .dailymed import DailyMedProvider
from .europepmc import EuropePmcProvider
from .nih_reporter import NihReporterProvider
from .openalex import OpenAlexProvider
from .openfda import OpenFdaProvider
from .opentargets import OpenTargetsProvider
from .rcsb import RcsbPdbProvider
from .rxnorm import RxNormProvider
from .uniprot import UniProtProvider


class ProviderHub:
    """Centralized shared services so agents never duplicate external API calls."""

    def __init__(self, settings: Settings) -> None:
        enabled = settings.enable_live_external
        self.openfda = OpenFdaProvider(api_key=settings.openfda_api_key, enabled=enabled)
        self.dailymed = DailyMedProvider(enabled=enabled)
        self.rxnorm = RxNormProvider(enabled=enabled)
        self.chembl = ChEMBLProvider(enabled=enabled)
        self.opentargets = OpenTargetsProvider(enabled=enabled)
        self.uniprot = UniProtProvider(enabled=enabled)
        self.rcsb = RcsbPdbProvider(enabled=enabled)
        self.alphafold = AlphaFoldProvider(enabled=enabled)
        self.europepmc = EuropePmcProvider(enabled=enabled)
        self.crossref = CrossrefProvider(mailto=settings.pubmed_email, enabled=enabled)
        self.openalex = OpenAlexProvider(api_key=settings.openalex_api_key, enabled=enabled)
        self.nih_reporter = NihReporterProvider(enabled=enabled)
        self.cdsco = CdscoProvider(enabled=enabled)

    async def enrich_compound_profile(self, compound_name: str) -> dict[str, Any]:
        """Run shared RxNorm, ChEMBL, Open Targets, OpenFDA, DailyMed, PDB & AlphaFold lookups concurrently."""
        rx_task = asyncio.create_task(self._safe(self.rxnorm.normalize_drug(compound_name)))
        chembl_task = asyncio.create_task(self._safe(self.chembl.get_compound_bioactivity(compound_name)))
        ot_task = asyncio.create_task(self._safe(self.opentargets.get_drug_targets(compound_name)))
        fda_task = asyncio.create_task(self._safe(self.openfda.get_safety_and_regulatory(compound_name)))
        dm_task = asyncio.create_task(self._safe(self.dailymed.search_spls(compound_name, limit=2)))
        pdb_task = asyncio.create_task(self._safe(self.rcsb.search_structures(compound_name, limit=3)))

        rxnorm_res, chembl_res, ot_res, fda_res, dm_res, pdb_res = await asyncio.gather(
            rx_task, chembl_task, ot_task, fda_task, dm_task, pdb_task
        )

        # Enrich primary target via UniProt + AlphaFold if Open Targets returned a gene symbol
        uniprot_res = None
        alphafold_res = None
        targets = (ot_res or {}).get("targets") or []
        if targets and targets[0].get("symbol"):
            uniprot_res = await self._safe(self.uniprot.lookup_gene_protein(targets[0]["symbol"]))
            if uniprot_res and uniprot_res.get("accession"):
                alphafold_res = await self._safe(self.alphafold.get_prediction(uniprot_res["accession"]))

        return {
            "rxnorm": rxnorm_res,
            "chembl": chembl_res,
            "opentargets": ot_res,
            "openfda": fda_res,
            "dailymed": dm_res or [],
            "rcsb_pdb": pdb_res or [],
            "uniprot": uniprot_res,
            "alphafold": alphafold_res,
        }

    async def run_live_health_checks(self, test_compound: str = "Metformin") -> list[dict[str, Any]]:
        """Execute real HTTP requests against every provider for the API Integration Status page."""
        await asyncio.gather(
            self._safe(self.rxnorm.normalize_drug(test_compound)),
            self._safe(self.openfda.get_safety_and_regulatory(test_compound)),
            self._safe(self.dailymed.search_spls(test_compound, limit=1)),
            self._safe(self.chembl.get_compound_bioactivity(test_compound)),
            self._safe(self.opentargets.get_drug_targets(test_compound)),
            self._safe(self.uniprot.lookup_gene_protein("PRKAA1")),
            self._safe(self.rcsb.search_structures(test_compound, limit=1)),
            self._safe(self.alphafold.get_prediction("Q13131")),
            self._safe(self.europepmc.search_literature(test_compound, limit=1)),
            self._safe(self.crossref.search_works(test_compound, limit=1)),
            self._safe(self.openalex.search_works(test_compound, limit=1)),
            self._safe(self.nih_reporter.search_projects(test_compound, limit=1)),
            self._safe(self.cdsco.check_accessibility()),
        )
        return GLOBAL_PROVIDER_REGISTRY.list_all()

    async def _safe(self, coro: Any) -> Any:
        try:
            return await coro
        except Exception:
            return None
