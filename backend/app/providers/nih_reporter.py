"""NIH RePORTER API v2 provider for public biomedical research funding."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class NihReporterProvider(BaseProvider):
    provider_id = "nih_reporter"
    provider_name = "NIH RePORTER API v2"
    category = "Research Funding"
    endpoint = "https://api.reporter.nih.gov/v2/projects/search"
    min_interval_seconds = 1.05  # Respect NIH <=1 req/sec recommendation
    attribution = "NIH RePORTER v2. Research grants indicate funding activity, not clinical efficacy."

    async def search_projects(self, term: str, limit: int = 3) -> list[dict[str, Any]]:
        body = {
            "criteria": {"advanced_text_search": {"operator": "and", "search_field": "all", "search_text": term}},
            "offset": 0,
            "limit": limit,
        }
        data = await self.request_json(
            "POST",
            self.endpoint,
            json_body=body,
            cache_key=f"nih_reporter:{term.lower()}:{limit}",
        )
        records: list[dict[str, Any]] = []
        for p in (data or {}).get("results", [])[:limit]:
            pnum = p.get("project_num")
            org = (p.get("organization") or {}).get("org_name", "Organization unspecified")
            records.append(
                {
                    "project_num": pnum,
                    "title": p.get("project_title") or "Untitled NIH Project",
                    "organization": org,
                    "fiscal_year": p.get("fiscal_year"),
                    "award_amount": p.get("award_amount"),
                    "url": f"https://reporter.nih.gov/project-details/{p.get('appl_id')}" if p.get("appl_id") else "https://reporter.nih.gov/",
                }
            )
        return records
