"""Crossref REST API provider for DOI & publication metadata verification."""

from __future__ import annotations

from typing import Any

from .base import BaseProvider


class CrossrefProvider(BaseProvider):
    provider_id = "crossref"
    provider_name = "Crossref Metadata API"
    category = "Scientific Literature"
    endpoint = "https://api.crossref.org/works"
    min_interval_seconds = 0.25
    attribution = "Crossref REST API."

    def __init__(self, mailto: str = "pharmanex-research@example.org", enabled: bool = True) -> None:
        super().__init__(configured=True, enabled=enabled)
        self.mailto = mailto

    async def search_works(self, term: str, limit: int = 4) -> list[dict[str, Any]]:
        data = await self.request_json(
            "GET",
            self.endpoint,
            params={"query": term, "rows": limit, "mailto": self.mailto},
            cache_key=f"crossref:{term.lower()}:{limit}",
        )
        items = ((data or {}).get("message") or {}).get("items", [])
        records: list[dict[str, Any]] = []
        for it in items[:limit]:
            doi = it.get("DOI")
            title = (it.get("title") or ["Untitled Work"])[0]
            pub_parts = (
                (it.get("published-print") or it.get("published-online") or it.get("created") or {})
                .get("date-parts", [[None]])[0]
            )
            pub_date = "-".join(str(p) for p in pub_parts if p) if pub_parts else "Date unspecified"
            records.append(
                {
                    "doi": doi,
                    "title": title,
                    "publisher": it.get("publisher"),
                    "journal": (it.get("container-title") or ["Crossref Indexed"])[0],
                    "pub_date": pub_date,
                    "is_referenced_by_count": it.get("is-referenced-by-count", 0),
                    "url": f"https://doi.org/{doi}" if doi else it.get("URL"),
                }
            )
        return records
