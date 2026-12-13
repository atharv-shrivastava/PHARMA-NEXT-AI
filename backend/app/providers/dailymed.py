"""DailyMed v2 Structured Product Labeling (SPL) provider."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class DailyMedProvider(BaseProvider):
    provider_id = "dailymed"
    provider_name = "NLM DailyMed (Structured Product Labeling v2)"
    category = "Safety & Regulatory"
    endpoint = "https://dailymed.nlm.nih.gov/dailymed/services/v2/"
    min_interval_seconds = 0.2
    attribution = "National Library of Medicine (NLM) DailyMed SPL Web Services."

    async def search_spls(self, term: str, limit: int = 3) -> list[dict[str, Any]]:
        data = await self.request_json(
            "GET",
            "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json",
            params={"drug_name": term, "pagesize": limit},
            cache_key=f"dailymed:spls:{term.lower()}:{limit}",
        )
        if not data or not data.get("data"):
            return []
        records: list[dict[str, Any]] = []
        for item in data["data"][:limit]:
            setid = item.get("setid", "")
            records.append(
                {
                    "setid": setid,
                    "title": item.get("title", "DailyMed SPL Record"),
                    "published_date": item.get("published_date"),
                    "spl_version": item.get("spl_version"),
                    "url": f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}" if setid else None,
                }
            )
        return records
