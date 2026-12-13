"""Shared provider base: TTL caching, rate throttling, retries with backoff, and health registry."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..models import utc_now_iso


@dataclass
class ProviderHealth:
    provider_id: str
    provider_name: str
    category: str
    endpoint: str
    configured: bool = True
    status: str = "untested"  # untested | connected | unavailable | error | auth_required
    last_checked: str | None = None
    last_success: str | None = None
    error_message: str | None = None
    attribution: str | None = None


class ProviderRegistry:
    """Tracks live connectivity status of all configured external providers."""

    def __init__(self) -> None:
        self._entries: dict[str, ProviderHealth] = {}

    def register(self, health: ProviderHealth) -> None:
        self._entries[health.provider_id] = health

    def mark_success(self, provider_id: str) -> None:
        h = self._entries.get(provider_id)
        if not h:
            return
        now = utc_now_iso()
        h.status = "connected"
        h.last_checked = now
        h.last_success = now
        h.error_message = None

    def mark_error(self, provider_id: str, error: str, status: str = "error") -> None:
        h = self._entries.get(provider_id)
        if not h:
            return
        h.status = status
        h.last_checked = utc_now_iso()
        h.error_message = error[:300]

    def list_all(self) -> list[dict[str, Any]]:
        return [
            {
                "provider_id": h.provider_id,
                "provider_name": h.provider_name,
                "category": h.category,
                "endpoint": h.endpoint,
                "configured": h.configured,
                "status": h.status,
                "last_checked": h.last_checked,
                "last_success": h.last_success,
                "error_message": h.error_message,
                "attribution": h.attribution,
            }
            for h in self._entries.values()
        ]


GLOBAL_PROVIDER_REGISTRY = ProviderRegistry()


class BaseProvider:
    """Base HTTP provider with rate-limiting, TTL cache, retries, and health tracking."""

    provider_id: str
    provider_name: str
    category: str
    endpoint: str
    min_interval_seconds: float = 0.1
    cache_ttl_seconds: float = 900.0
    attribution: str | None = None

    def __init__(self, configured: bool = True, enabled: bool = True) -> None:
        self.configured = configured
        self.enabled = enabled
        self._cache: dict[str, tuple[float, Any]] = {}
        self._last_req_ts: float = 0.0
        self._lock = asyncio.Lock()
        GLOBAL_PROVIDER_REGISTRY.register(
            ProviderHealth(
                provider_id=self.provider_id,
                provider_name=self.provider_name,
                category=self.category,
                endpoint=self.endpoint,
                configured=configured,
                status="untested" if configured else "auth_required",
                attribution=self.attribution,
            )
        )

    def _get_cached(self, key: str) -> Any | None:
        item = self._cache.get(key)
        if not item:
            return None
        ts, val = item
        if time.monotonic() - ts > self.cache_ttl_seconds:
            self._cache.pop(key, None)
            return None
        return val

    def _set_cached(self, key: str, val: Any) -> None:
        self._cache[key] = (time.monotonic(), val)

    async def _throttle(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_req_ts
            if elapsed < self.min_interval_seconds:
                await asyncio.sleep(self.min_interval_seconds - elapsed)
            self._last_req_ts = time.monotonic()

    async def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 8.0,
        retries: int = 1,
        cache_key: str | None = None,
        allow_404: bool = True,
    ) -> Any:
        if not self.enabled:
            GLOBAL_PROVIDER_REGISTRY.mark_error(self.provider_id, "Live external queries disabled.", "unavailable")
            raise RuntimeError("Live external queries disabled.")

        if cache_key:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            await self._throttle()
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        headers=headers,
                    )
                    if allow_404 and resp.status_code == 404:
                        GLOBAL_PROVIDER_REGISTRY.mark_success(self.provider_id)
                        return None
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                        await asyncio.sleep(0.35 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    GLOBAL_PROVIDER_REGISTRY.mark_success(self.provider_id)
                    if cache_key:
                        self._set_cached(cache_key, data)
                    return data
            except Exception as exc:
                last_exc = exc
                if attempt < retries:
                    await asyncio.sleep(0.35 * (2**attempt))

        err_msg = str(last_exc) if last_exc else "Unknown HTTP error"
        GLOBAL_PROVIDER_REGISTRY.mark_error(self.provider_id, err_msg, "unavailable")
        raise RuntimeError(err_msg)
