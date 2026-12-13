"""Optional India CDSCO regulatory source adapter (webpage/document verification)."""

from __future__ import annotations

from typing import Any
import httpx

from .base import BaseProvider, GLOBAL_PROVIDER_REGISTRY


class CdscoProvider(BaseProvider):
    provider_id = "cdsco"
    provider_name = "CDSCO India Regulatory Portal (Optional Webpage)"
    category = "India Regulatory"
    endpoint = "https://cdsco.gov.in/opencms/opencms/en/Approval_new/Approved-New-Drugs"
    min_interval_seconds = 1.0
    attribution = "Central Drugs Standard Control Organisation (CDSCO), India. No public JSON API; verify extracted records against official PDFs."

    async def check_accessibility(self) -> dict[str, Any]:
        if not self.enabled:
            GLOBAL_PROVIDER_REGISTRY.mark_error(self.provider_id, "External live queries disabled.", "unavailable")
            return {"accessible": False, "url": self.endpoint, "note": "Live external queries disabled."}
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(self.endpoint)
                if resp.status_code == 200:
                    GLOBAL_PROVIDER_REGISTRY.mark_success(self.provider_id)
                    return {
                        "accessible": True,
                        "url": self.endpoint,
                        "note": "CDSCO portal reachable; official approvals are published as HTML/PDF lists requiring manual/PDF verification.",
                    }
                GLOBAL_PROVIDER_REGISTRY.mark_error(self.provider_id, f"HTTP {resp.status_code}", "unavailable")
                return {"accessible": False, "url": self.endpoint, "note": f"HTTP {resp.status_code}"}
        except Exception as exc:
            GLOBAL_PROVIDER_REGISTRY.mark_error(self.provider_id, str(exc), "unavailable")
            return {"accessible": False, "url": self.endpoint, "note": str(exc)}
