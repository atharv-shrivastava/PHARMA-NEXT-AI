"""PharmaNex FastAPI modular monolith application (PRD Section 10 & 11)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, Field

from .agents.base import AgentContext
from .agents.master_agent import MasterAgent
from .agents.pubmed import PubMedAgent
from .auth import DEMO_USERS, create_signed_token, ensure_user_seeded, resolve_user_context
from .config import Settings, get_settings
from .db import PharmaNexDB
from .models import (
    ChatAcceptedResponse,
    ChatRequest,
    CompoundSearchResponse,
    CompoundStructure,
    ConversationSummary,
    DocumentMetadata,
    DocumentPagePreview,
    MessageRecord,
    ReportDetail,
    ReportRequest,
    UserContext,
)
from .providers.base import GLOBAL_PROVIDER_REGISTRY
from .providers.hub import ProviderHub
from .services.compound_service import CompoundService
from .services.comprehensive_report import ComprehensiveReportService
from .services.pdf_service import PdfService, PdfValidationError
from .services.questionnaire_service import QuestionnaireService
from .services.report_service import ReportService


class QuestionnaireCreatePayload(BaseModel):
    compound_id: str | None = None
    compound_name: str = Field(..., min_length=1)
    selected_question_ids: list[str] = Field(default_factory=list)
    custom_questions: list[dict[str, str]] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)


class AppContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = PharmaNexDB(settings.database_path)
        self.compound_service = CompoundService(enable_live_pubchem=settings.enable_live_external)
        self.pdf_service = PdfService(db=self.db, settings=settings)
        self.provider_hub = ProviderHub(settings)
        self.master_agent = MasterAgent(
            db=self.db,
            settings=settings,
            compound_service=self.compound_service,
            pdf_service=self.pdf_service,
        )
        self.master_agent.agents["research"] = PubMedAgent(
            email=settings.pubmed_email,
            provider_hub=self.provider_hub,
        )
        self.report_service = ReportService(db=self.db, settings=settings)
        self.questionnaire_service = QuestionnaireService(
            db=self.db,
            master_agent=self.master_agent,
            compound_service=self.compound_service,
            provider_hub=self.provider_hub,
        )
        self.comprehensive_report_service = ComprehensiveReportService(db=self.db, settings=settings)
        self.master_agent.questionnaire_service = self.questionnaire_service
        self.master_agent.comprehensive_report_service = self.comprehensive_report_service


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    container = AppContainer(settings)

    app = FastAPI(
        title="PharmaNex Research Workspace API",
        version="1.0.0",
        description="Modular monolith backend for PharmaNex 3D Molecular Navigation + Multi-Agent Evidence Synthesis.",
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_current_user(user: UserContext = Depends(resolve_user_context)) -> UserContext:
        return ensure_user_seeded(container.db, user)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "product": "PharmaNex",
            "version": "1.0.0",
            "demo_mode": settings.demo_mode,
            "live_external_enabled": settings.enable_live_external,
        }

    @app.get("/api/workspace/me")
    async def workspace_me(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
        token = create_signed_token(user, settings.auth_secret)
        return {
            "user": user.model_dump(),
            "token": token,
            "demo_accounts": [u.model_dump() for u in DEMO_USERS.values()] if settings.demo_mode else [],
            "limits": {
                "max_pdf_bytes": settings.max_pdf_bytes,
                "max_pdf_pages": settings.max_pdf_pages,
                "max_files_per_conversation": settings.max_files_per_conversation,
            },
        }

    # ---- Compounds ----

    @app.get("/api/compounds/search", response_model=CompoundSearchResponse)
    async def search_compounds(
        q: str = Query(default=""),
        user: UserContext = Depends(get_current_user),
    ) -> CompoundSearchResponse:
        return await container.compound_service.search(q)

    @app.get("/api/compounds/{compound_id}/structure", response_model=CompoundStructure)
    async def get_compound_structure(
        compound_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> CompoundStructure:
        struct = await container.compound_service.get_structure(compound_id)
        if not struct:
            raise HTTPException(status_code=404, detail=f"Compound '{compound_id}' not found.")
        return struct

    @app.get("/api/molecule/{compound}", response_model=CompoundStructure)
    async def get_molecule_by_name_or_id(
        compound: str,
        user: UserContext = Depends(get_current_user),
    ) -> CompoundStructure:
        struct = await container.compound_service.get_structure(compound)
        if struct:
            return struct
        search_res = await container.compound_service.search(compound)
        if not search_res.results:
            raise HTTPException(status_code=404, detail=f"Compound '{compound}' could not be resolved.")
        resolved = await container.compound_service.get_structure(search_res.results[0].compound_id)
        if not resolved:
            raise HTTPException(status_code=404, detail=f"Structure unavailable for '{compound}'.")
        return resolved

    # ---- Module direct exploration (for 6-node 3D navigation clicks) ----

    @app.get("/api/modules/{module_id}")
    async def explore_module(
        module_id: str,
        q: str = Query(default=""),
        compound_id: str | None = Query(default=None),
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        if module_id not in container.master_agent.agents:
            raise HTTPException(status_code=404, detail=f"Unknown research module '{module_id}'.")
        compound_name = None
        if compound_id:
            rec = container.compound_service.get_by_id(compound_id)
            compound_name = rec["canonical_name"] if rec else None
        if not q and not compound_name:
            raise HTTPException(status_code=400, detail="Provide a compound query 'q' or 'compound_id'.")
        agent = container.master_agent.agents[module_id]
        ctx = AgentContext(
            request_id=f"mod-{module_id}",
            workspace_id=user.workspace_id,
            owner_id=user.user_id,
            query=q or compound_name or "",
            compound_id=compound_id,
            compound_name=compound_name or q,
            timeout_seconds=settings.agent_timeout_seconds,
            enable_live_external=settings.enable_live_external,
        )
        resp = await agent.execute_with_resilience(ctx)
        return resp.model_dump()

    # ---- Chat & SSE Streaming ----

    @app.post("/api/chat", response_model=ChatAcceptedResponse)
    async def submit_chat(
        payload: ChatRequest,
        user: UserContext = Depends(get_current_user),
    ) -> ChatAcceptedResponse:
        try:
            state = await container.master_agent.submit_chat(payload, user)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return ChatAcceptedResponse(
            request_id=state.request_id,
            conversation_id=state.conversation_id,
            stream_url=f"/api/chat/{state.request_id}/events",
        )

    @app.get("/api/chat/{request_id}/events")
    async def stream_chat_events(
        request_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> StreamingResponse:
        try:
            container.master_agent.verify_request_access(request_id, user)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        gen = container.master_agent.subscribe_events(request_id, user)

        async def event_stream():
            try:
                async for ev in gen:
                    event_name = ev.get("event", "message")
                    yield f"event: {event_name}\ndata: {json.dumps(ev)}\n\n"
            except PermissionError:
                yield f"event: request.failed\ndata: {json.dumps({'error': 'Access denied'})}\n\n"
            except KeyError:
                yield f"event: request.failed\ndata: {json.dumps({'error': 'Request not found'})}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/chat/{request_id}/cancel")
    async def cancel_chat(
        request_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            found = await container.master_agent.cancel_request(request_id, user)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not found:
            raise HTTPException(status_code=404, detail="Request not found.")
        return {"request_id": request_id, "status": "cancelling"}

    # ---- Documents & PDF Ingestion ----

    @app.post("/api/documents", response_model=DocumentMetadata, status_code=status.HTTP_201_CREATED)
    async def upload_document(
        file: UploadFile = File(...),
        user: UserContext = Depends(get_current_user),
    ) -> DocumentMetadata:
        data = await file.read()
        try:
            return container.pdf_service.ingest_upload(
                workspace_id=user.workspace_id,
                owner_id=user.user_id,
                filename=file.filename or "upload.pdf",
                content_type=file.content_type,
                data=data,
            )
        except PdfValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/documents", response_model=list[DocumentMetadata])
    async def list_documents(user: UserContext = Depends(get_current_user)) -> list[DocumentMetadata]:
        return container.pdf_service.list_documents(user.workspace_id, user.user_id)

    @app.get("/api/documents/{document_id}", response_model=DocumentMetadata)
    async def get_document(
        document_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> DocumentMetadata:
        doc = container.pdf_service.get_document_metadata(document_id, user.workspace_id, user.user_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        return doc

    @app.post("/api/documents/{document_id}/retry", response_model=DocumentMetadata)
    async def retry_document(
        document_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> DocumentMetadata:
        try:
            return container.pdf_service.process_document(document_id, user.workspace_id, user.user_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/documents/{document_id}/pages/{page_number}", response_model=DocumentPagePreview)
    async def get_document_page_preview(
        document_id: str,
        page_number: int,
        user: UserContext = Depends(get_current_user),
    ) -> DocumentPagePreview:
        preview = container.pdf_service.get_page_preview(
            document_id=document_id,
            page_number=page_number,
            workspace_id=user.workspace_id,
            owner_id=user.user_id,
        )
        if not preview:
            raise HTTPException(status_code=404, detail="Document or page not found.")
        return preview

    @app.get("/api/documents/{document_id}/file")
    async def download_document_file(
        document_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> FileResponse:
        res = container.pdf_service.get_file_path(document_id, user.workspace_id, user.user_id)
        if not res:
            raise HTTPException(status_code=404, detail="Document file not found.")
        path, filename = res
        return FileResponse(path=path, media_type="application/pdf", filename=filename)

    @app.delete("/api/documents/{document_id}")
    async def delete_document(
        document_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = container.pdf_service.delete_document(document_id, user.workspace_id, user.user_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Document not found.")
        return {"document_id": document_id, "status": "deleted"}

    # ---- Conversations ----

    @app.get("/api/conversations", response_model=list[ConversationSummary])
    async def list_conversations(user: UserContext = Depends(get_current_user)) -> list[ConversationSummary]:
        rows = container.db.list_conversations(user.workspace_id, user.user_id)
        return [
            ConversationSummary(
                conversation_id=r["conversation_id"],
                title=r["title"],
                selected_compound_id=r["selected_compound_id"],
                selected_compound_name=r["selected_compound_name"],
                status=r["status"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                message_count=r["message_count"],
            )
            for r in rows
        ]

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(
        conversation_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        conv, msgs = container.db.get_conversation_messages(conversation_id, user.workspace_id, user.user_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return {
            "conversation": conv,
            "messages": [
                MessageRecord(
                    message_id=m["message_id"],
                    conversation_id=m["conversation_id"],
                    role=m["role"],
                    content=m["content"],
                    attachments=json.loads(m["attachments_json"]),
                    request_id=m["request_id"],
                    created_at=m["created_at"],
                    completion_status=m["completion_status"],
                    metadata=json.loads(m["metadata_json"]),
                ).model_dump()
                for m in msgs
            ],
        }

    # ---- Reports ----

    @app.post("/api/reports", response_model=ReportDetail)
    async def create_report(
        payload: ReportRequest,
        user: UserContext = Depends(get_current_user),
    ) -> ReportDetail:
        try:
            return container.report_service.generate_report(
                request_id=payload.request_id,
                conversation_id=payload.conversation_id,
                workspace_id=user.workspace_id,
                owner_id=user.user_id,
                title=payload.title,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/reports/{report_id}", response_model=ReportDetail)
    async def get_report(
        report_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> ReportDetail:
        rep = container.report_service.get_report(report_id, user.workspace_id, user.user_id)
        if not rep:
            raise HTTPException(status_code=404, detail="Report not found.")
        return rep

    @app.get("/api/reports/{report_id}/pdf")
    async def download_report_pdf(
        report_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> FileResponse:
        res = container.report_service.get_report_pdf_path(report_id, user.workspace_id, user.user_id)
        if not res:
            raise HTTPException(status_code=404, detail="Report PDF not found.")
        path, filename = res
        return FileResponse(path=path, media_type="application/pdf", filename=filename)

    @app.get("/api/reports/{report_id}/download")
    async def download_comprehensive_report_pdf(
        report_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> FileResponse:
        res = container.report_service.get_report_pdf_path(report_id, user.workspace_id, user.user_id)
        if not res:
            raise HTTPException(status_code=404, detail="Report PDF not found.")
        path, filename = res
        return FileResponse(path=path, media_type="application/pdf", filename=filename)

    @app.get("/api/reports")
    async def list_reports(user: UserContext = Depends(get_current_user)) -> list[dict[str, Any]]:
        return container.comprehensive_report_service.list_reports(user)

    @app.delete("/api/reports/{report_id}")
    async def delete_report(
        report_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = container.comprehensive_report_service.delete_report(report_id, user)
        if not ok:
            raise HTTPException(status_code=404, detail="Report not found.")
        return {"report_id": report_id, "status": "deleted"}

    # ---- Research Questionnaire & Automated Comprehensive Reports ----

    @app.get("/api/research/questionnaire/defaults")
    async def get_default_questionnaire(user: UserContext = Depends(get_current_user)) -> list[dict[str, Any]]:
        return container.questionnaire_service.get_default_questionnaire()

    @app.post("/api/research/questions")
    async def create_research_questionnaire(
        payload: QuestionnaireCreatePayload,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        return container.questionnaire_service.create_research_run(
            user=user,
            compound_id=payload.compound_id,
            compound_name=payload.compound_name,
            selected_question_ids=payload.selected_question_ids,
            custom_questions=payload.custom_questions,
            document_ids=payload.document_ids,
        )

    @app.post("/api/research/{research_id}/run")
    async def run_research_questionnaire(
        research_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            return await container.questionnaire_service.execute_research_run(research_id, user)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/research/{research_id}/questions")
    async def get_research_questions(
        research_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        run = container.questionnaire_service.get_research_run(research_id, user)
        if not run:
            raise HTTPException(status_code=404, detail="Research run not found.")
        return run

    @app.post("/api/research/{research_id}/report/generate")
    async def generate_comprehensive_report(
        research_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        run = container.questionnaire_service.get_research_run(research_id, user)
        if not run:
            raise HTTPException(status_code=404, detail="Research run not found.")
        return container.comprehensive_report_service.generate_from_research_run(run, user)

    @app.get("/api/research/{research_id}/report")
    async def get_research_report_status(
        research_id: str,
        user: UserContext = Depends(get_current_user),
    ) -> dict[str, Any]:
        run = container.questionnaire_service.get_research_run(research_id, user)
        if not run:
            raise HTTPException(status_code=404, detail="Research run not found.")
        reports = [r for r in container.comprehensive_report_service.list_reports(user) if r.get("research_id") == research_id]
        return {"research_id": research_id, "status": run["status"], "reports": reports}

    # ---- API Provider Integration Status ----

    @app.get("/api/providers/status")
    async def get_providers_status(user: UserContext = Depends(get_current_user)) -> list[dict[str, Any]]:
        return GLOBAL_PROVIDER_REGISTRY.list_all()

    @app.post("/api/providers/test")
    async def run_providers_live_test(
        compound: str = Query(default="Metformin"),
        user: UserContext = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return await container.provider_hub.run_live_health_checks(test_compound=compound)

    dist_dir = settings.internal_data_dir.parent.parent / "frontend" / "dist"
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
