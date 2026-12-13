"""Open Targets Platform GraphQL API provider."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class OpenTargetsProvider(BaseProvider):
    provider_id = "opentargets"
    provider_name = "Open Targets Platform GraphQL"
    category = "Target & Disease Associations"
    endpoint = "https://api.platform.opentargets.org/api/v4/graphql"
    min_interval_seconds = 0.2
    attribution = "Open Targets Platform. Association scores are prioritization measures, not proof of clinical therapy."

    async def get_drug_targets(self, term: str) -> dict[str, Any] | None:
        search_q = """
        query SearchDrug($q: String!) {
          search(queryString: $q, entityNames: ["drug"], page: {index: 0, size: 1}) {
            hits { id name entity }
          }
        }
        """
        s_res = await self.request_json(
            "POST",
            self.endpoint,
            json_body={"query": search_q, "variables": {"q": term}},
            cache_key=f"opentargets:search:{term.lower()}",
        )
        hits = ((s_res or {}).get("data") or {}).get("search", {}).get("hits", [])
        if not hits:
            return None
        drug_id = hits[0]["id"]

        detail_q = """
        query DrugDetail($id: String!) {
          drug(chemblId: $id) {
            id
            name
            mechanismsOfAction {
              rows {
                mechanismOfAction
                targets { id approvedSymbol approvedName }
              }
            }
            indications {
              rows {
                disease { id name }
              }
            }
          }
        }
        """
        d_res = await self.request_json(
            "POST",
            self.endpoint,
            json_body={"query": detail_q, "variables": {"id": drug_id}},
            cache_key=f"opentargets:drug:{drug_id}",
        )
        drug = ((d_res or {}).get("data") or {}).get("drug")
        if not drug:
            return None

        targets: list[dict[str, Any]] = []
        for row in (drug.get("mechanismsOfAction") or {}).get("rows", []):
            for t in row.get("targets", []):
                targets.append(
                    {
                        "ensembl_id": t.get("id"),
                        "symbol": t.get("approvedSymbol"),
                        "name": t.get("approvedName"),
                        "mechanism": row.get("mechanismOfAction"),
                    }
                )

        indications = [
            {
                "disease": r.get("disease", {}).get("name"),
                "disease_id": r.get("disease", {}).get("id"),
            }
            for r in ((drug.get("indications") or {}).get("rows", []))[:6]
        ]

        return {
            "drug_id": drug_id,
            "name": drug.get("name"),
            "targets": targets[:6],
            "indications": indications,
            "url": f"https://platform.opentargets.org/drug/{drug_id}",
        }
