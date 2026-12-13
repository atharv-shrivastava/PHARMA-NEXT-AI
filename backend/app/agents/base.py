"""Base contract, execution context, and retry/timeout resilience for specialist agents."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..models import AgentResponse, AgentStatus, SourceScope, utc_now_iso


@dataclass
class AgentContext:
    request_id: str
    workspace_id: str
    owner_id: str
    query: str
    compound_id: str | None = None
    compound_name: str | None = None
    document_ids: list[str] = field(default_factory=list)
    source_scope: SourceScope = SourceScope.ALL_SOURCES
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    timeout_seconds: float = 10.0
    enable_live_external: bool = True


class SpecialistAgent(ABC):
    """Unified logical contract for all six PharmaNex specialist agents (PRD 7.3)."""

    agent_name: str
    module_id: str
    is_mock: bool = False

    @abstractmethod
    async def run(self, ctx: AgentContext) -> AgentResponse:
        """Execute domain retrieval and return a structured AgentResponse."""

    async def execute_with_resilience(
        self,
        ctx: AgentContext,
        retries: int = 1,
    ) -> AgentResponse:
        started = time.perf_counter()
        last_exc: Exception | None = None

        for attempt in range(retries + 1):
            if ctx.cancel_event.is_set():
                return AgentResponse(
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    status=AgentStatus.FAILED,
                    query=ctx.query,
                    executed_at=utc_now_iso(),
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    error_details="Request cancelled before agent completion.",
                )
            try:
                resp = await asyncio.wait_for(self.run(ctx), timeout=ctx.timeout_seconds)
                resp.duration_ms = int((time.perf_counter() - started) * 1000)
                return resp
            except asyncio.TimeoutError:
                return AgentResponse(
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    status=AgentStatus.TIMEOUT,
                    query=ctx.query,
                    executed_at=utc_now_iso(),
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    limitations=[f"{self.agent_name} timed out after {ctx.timeout_seconds:.1f}s."],
                    error_details=f"Agent exceeded per-agent timeout of {ctx.timeout_seconds:.1f}s.",
                )
            except asyncio.CancelledError:
                return AgentResponse(
                    agent_name=self.agent_name,
                    module_id=self.module_id,
                    status=AgentStatus.FAILED,
                    query=ctx.query,
                    executed_at=utc_now_iso(),
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    error_details="Agent task was cancelled.",
                )
            except Exception as exc:
                last_exc = exc
                if attempt < retries:
                    await asyncio.sleep(0.25 * (2**attempt))

        return AgentResponse(
            agent_name=self.agent_name,
            module_id=self.module_id,
            status=AgentStatus.FAILED,
            query=ctx.query,
            executed_at=utc_now_iso(),
            duration_ms=int((time.perf_counter() - started) * 1000),
            limitations=[f"{self.agent_name} failed to query its source adapter."],
            error_details=str(last_exc) if last_exc else "Unknown agent error",
        )
