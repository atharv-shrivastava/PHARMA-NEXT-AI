"""OpenAlex API provider for bibliometric & citation network discovery."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class OpenAlexProvider(BaseProvider):
    provider_id = "openalex"
    provider_name = "OpenAlex Research Discovery API"
    category = "Scientific Literature"
    endpoint = "https://api.openalex.org/works"
    min_interval_seconds = 0.2
    attribution = "OpenAlex. Citation counts are bibliometric signals, not measures of scientific truth."

    def __init__(self, api_key: str | None = None, enabled: bool = True) -> None:
        super().__init__(configured=True, enabled=enabled)
        self.api_key = api_key

    async def search_works(self, term: str, limit: int = 4) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"search": term, "per-page": limit, "sort": "cited_by_count:desc"}
        if self.api_key:
            params["api_key"] = self.api_key
        data = await self.request_json(
            "GET",
            self.endpoint,
            params=params,
            cache_key=f"openalex:{term.lower()}:{limit}",
        )
        records: list[dict[str, Any]] = []
        for w in (data or {}).get("results", [])[:limit]:
            doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
            records.append(
                {
                    "openalex_id": w.get("id"),
                    "doi": doi,
                    "title": w.get("title") or "Untitled Work",
                    "publication_year": w.get("publication_year"),
                    "cited_by_count": w.get("cited_by_count", 0),
                    "is_oa": (w.get("open_access") or {}).get("is_oa", False),
                    "url": w.get("doi") or w.get("id"),
                }
            )
        return records
