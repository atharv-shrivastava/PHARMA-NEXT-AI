"""SQLite persistence repository enforcing workspace/user isolation."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .models import utc_now_iso


class PharmaNexDB:
    """Thread-safe SQLite storage with strict workspace & owner scoping."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    auth_subject TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id)
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    selected_compound_id TEXT,
                    selected_compound_name TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    request_id TEXT,
                    completion_status TEXT NOT NULL DEFAULT 'completed',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    storage_key TEXT NOT NULL,
                    checksum TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    mime_type TEXT NOT NULL,
                    ingestion_status TEXT NOT NULL,
                    ocr_status TEXT NOT NULL DEFAULT 'not_required',
                    ocr_pages INTEGER NOT NULL DEFAULT 0,
                    native_pages INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    retention_state TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    page_range TEXT NOT NULL,
                    section TEXT NOT NULL,
                    chunk_order INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    extraction_method TEXT NOT NULL,
                    ocr_status TEXT NOT NULL,
                    source_location_json TEXT NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents(document_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS agent_runs (
                    run_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    module_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT,
                    duration_ms INTEGER DEFAULT 0,
                    query TEXT NOT NULL,
                    error TEXT,
                    source_count INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS evidence_records (
                    evidence_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    module_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    source_url TEXT,
                    source_id TEXT,
                    retrieved_at TEXT NOT NULL,
                    published_at TEXT,
                    claim TEXT NOT NULL,
                    excerpt TEXT NOT NULL,
                    document_location_json TEXT,
                    data_status TEXT NOT NULL,
                    limitations TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS reports (
                    report_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    generated_file_key TEXT NOT NULL,
                    version TEXT NOT NULL,
                    generated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_docs_ws ON documents(workspace_id, owner_id, ingestion_status);
                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON document_chunks(document_id, workspace_id, owner_id);
                CREATE INDEX IF NOT EXISTS idx_conv_ws ON conversations(workspace_id, owner_id, updated_at);
                CREATE INDEX IF NOT EXISTS idx_evidence_req ON evidence_records(request_id, workspace_id, owner_id);
                """
            )

    def ensure_user_workspace(
        self,
        user_id: str,
        workspace_id: str,
        display_name: str,
        role: str,
    ) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO workspaces(workspace_id, name, created_at) VALUES (?, ?, ?)",
                (workspace_id, f"{display_name}'s Workspace", now),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO users(user_id, workspace_id, display_name, role, auth_subject, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, workspace_id, display_name, role, user_id, now),
            )

    # ---- Conversations & Messages ----

    def create_or_get_conversation(
        self,
        conversation_id: str,
        workspace_id: str,
        owner_id: str,
        title: str,
        compound_id: str | None = None,
        compound_name: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if row is not None:
                if row["workspace_id"] != workspace_id or row["owner_id"] != owner_id:
                    raise PermissionError("Conversation belongs to another workspace or user.")
                if compound_id and row["selected_compound_id"] != compound_id:
                    conn.execute(
                        "UPDATE conversations SET selected_compound_id = ?, selected_compound_name = ?, updated_at = ? WHERE conversation_id = ?",
                        (compound_id, compound_name, now, conversation_id),
                    )
                return dict(row)

            conn.execute(
                """
                INSERT INTO conversations(
                    conversation_id, workspace_id, owner_id, title,
                    selected_compound_id, selected_compound_name, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (conversation_id, workspace_id, owner_id, title, compound_id, compound_name, now, now),
            )
            return {
                "conversation_id": conversation_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
                "title": title,
                "selected_compound_id": compound_id,
                "selected_compound_name": compound_name,
                "status": "active",
                "created_at": now,
                "updated_at": now,
            }

    def list_conversations(self, workspace_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.message_id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON c.conversation_id = m.conversation_id
                WHERE c.workspace_id = ? AND c.owner_id = ?
                GROUP BY c.conversation_id
                ORDER BY c.updated_at DESC
                """,
                (workspace_id, owner_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_conversation_messages(
        self, conversation_id: str, workspace_id: str, owner_id: str
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        with self.connection() as conn:
            conv = conn.execute(
                """
                SELECT * FROM conversations
                WHERE conversation_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (conversation_id, workspace_id, owner_id),
            ).fetchone()
            if conv is None:
                return None, []
            msgs = conn.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ? AND workspace_id = ? AND owner_id = ?
                ORDER BY created_at ASC
                """,
                (conversation_id, workspace_id, owner_id),
            ).fetchall()
            return dict(conv), [dict(m) for m in msgs]

    def add_message(
        self,
        message_id: str,
        conversation_id: str,
        workspace_id: str,
        owner_id: str,
        role: str,
        content: str,
        attachments: list[str] | None = None,
        request_id: str | None = None,
        completion_status: str = "completed",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO messages(
                    message_id, conversation_id, workspace_id, owner_id,
                    role, content, attachments_json, request_id,
                    completion_status, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    conversation_id,
                    workspace_id,
                    owner_id,
                    role,
                    content,
                    json.dumps(attachments or []),
                    request_id,
                    completion_status,
                    json.dumps(metadata or {}),
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (now, conversation_id),
            )

    def update_message(
        self,
        message_id: str,
        workspace_id: str,
        owner_id: str,
        content: str,
        completion_status: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE messages
                SET content = ?, completion_status = ?, metadata_json = ?
                WHERE message_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (
                    content,
                    completion_status,
                    json.dumps(metadata or {}),
                    message_id,
                    workspace_id,
                    owner_id,
                ),
            )

    # ---- Documents & Chunks ----

    def insert_document(self, doc: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO documents(
                    document_id, workspace_id, owner_id, filename, storage_key,
                    checksum, size_bytes, page_count, mime_type, ingestion_status,
                    ocr_status, ocr_pages, native_pages, error_message,
                    retention_state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    doc["document_id"],
                    doc["workspace_id"],
                    doc["owner_id"],
                    doc["filename"],
                    doc["storage_key"],
                    doc["checksum"],
                    doc["size_bytes"],
                    doc.get("page_count", 0),
                    doc["mime_type"],
                    doc["ingestion_status"],
                    doc.get("ocr_status", "not_required"),
                    doc.get("ocr_pages", 0),
                    doc.get("native_pages", 0),
                    doc.get("error_message"),
                    doc["created_at"],
                    doc["updated_at"],
                ),
            )

    def update_document_status(
        self,
        document_id: str,
        workspace_id: str,
        owner_id: str,
        ingestion_status: str,
        page_count: int | None = None,
        ocr_status: str | None = None,
        ocr_pages: int | None = None,
        native_pages: int | None = None,
        error_message: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT * FROM documents WHERE document_id = ? AND workspace_id = ? AND owner_id = ?",
                (document_id, workspace_id, owner_id),
            ).fetchone()
            if existing is None:
                return
            conn.execute(
                """
                UPDATE documents
                SET ingestion_status = ?,
                    page_count = ?,
                    ocr_status = ?,
                    ocr_pages = ?,
                    native_pages = ?,
                    error_message = ?,
                    updated_at = ?
                WHERE document_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (
                    ingestion_status,
                    page_count if page_count is not None else existing["page_count"],
                    ocr_status if ocr_status is not None else existing["ocr_status"],
                    ocr_pages if ocr_pages is not None else existing["ocr_pages"],
                    native_pages if native_pages is not None else existing["native_pages"],
                    error_message,
                    now,
                    document_id,
                    workspace_id,
                    owner_id,
                ),
            )

    def replace_document_chunks(
        self,
        document_id: str,
        workspace_id: str,
        owner_id: str,
        chunks: list[dict[str, Any]],
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "DELETE FROM document_chunks WHERE document_id = ? AND workspace_id = ? AND owner_id = ?",
                (document_id, workspace_id, owner_id),
            )
            for c in chunks:
                conn.execute(
                    """
                    INSERT INTO document_chunks(
                        chunk_id, document_id, workspace_id, owner_id,
                        page_number, page_range, section, chunk_order,
                        text, embedding_json, extraction_method, ocr_status,
                        source_location_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c["chunk_id"],
                        document_id,
                        workspace_id,
                        owner_id,
                        c["page_number"],
                        c["page_range"],
                        c["section"],
                        c["chunk_order"],
                        c["text"],
                        json.dumps(c["embedding"]),
                        c["extraction_method"],
                        c["ocr_status"],
                        json.dumps(c["source_location"]),
                    ),
                )

    def get_document(
        self, document_id: str, workspace_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT d.*, (SELECT COUNT(*) FROM document_chunks dc WHERE dc.document_id = d.document_id) AS chunk_count
                FROM documents d
                WHERE d.document_id = ? AND d.workspace_id = ? AND d.owner_id = ?
                  AND d.ingestion_status != 'deleted'
                """,
                (document_id, workspace_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def list_documents(self, workspace_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT d.*, (SELECT COUNT(*) FROM document_chunks dc WHERE dc.document_id = d.document_id) AS chunk_count
                FROM documents d
                WHERE d.workspace_id = ? AND d.owner_id = ?
                  AND d.ingestion_status != 'deleted'
                ORDER BY d.created_at DESC
                """,
                (workspace_id, owner_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_document(
        self, document_id: str, workspace_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE document_id = ? AND workspace_id = ? AND owner_id = ?",
                (document_id, workspace_id, owner_id),
            ).fetchone()
            if row is None:
                return None
            # Hard-delete indexed chunks & embeddings immediately (PRD 12.1)
            conn.execute(
                "DELETE FROM document_chunks WHERE document_id = ? AND workspace_id = ? AND owner_id = ?",
                (document_id, workspace_id, owner_id),
            )
            conn.execute(
                """
                UPDATE documents
                SET ingestion_status = 'deleted', retention_state = 'purged', updated_at = ?
                WHERE document_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (now, document_id, workspace_id, owner_id),
            )
            return dict(row)

    def get_scoped_chunks(
        self,
        workspace_id: str,
        owner_id: str,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if document_ids:
                placeholders = ",".join("?" for _ in document_ids)
                rows = conn.execute(
                    f"""
                    SELECT dc.*, d.filename
                    FROM document_chunks dc
                    JOIN documents d ON dc.document_id = d.document_id
                    WHERE dc.workspace_id = ? AND dc.owner_id = ?
                      AND d.ingestion_status = 'indexed'
                      AND dc.document_id IN ({placeholders})
                    ORDER BY dc.document_id, dc.chunk_order
                    """,
                    (workspace_id, owner_id, *document_ids),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT dc.*, d.filename
                    FROM document_chunks dc
                    JOIN documents d ON dc.document_id = d.document_id
                    WHERE dc.workspace_id = ? AND dc.owner_id = ?
                      AND d.ingestion_status = 'indexed'
                    ORDER BY dc.document_id, dc.chunk_order
                    """,
                    (workspace_id, owner_id),
                ).fetchall()
            return [dict(r) for r in rows]

    # ---- Agent Runs & Evidence ----

    def save_agent_run(self, run: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO agent_runs(
                    run_id, request_id, workspace_id, owner_id, agent_name,
                    module_id, status, start_time, end_time, duration_ms,
                    query, error, source_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run["run_id"],
                    run["request_id"],
                    run["workspace_id"],
                    run["owner_id"],
                    run["agent_name"],
                    run["module_id"],
                    run["status"],
                    run["start_time"],
                    run.get("end_time"),
                    run.get("duration_ms", 0),
                    run["query"],
                    run.get("error"),
                    run.get("source_count", 0),
                ),
            )

    def save_evidence_records(
        self,
        request_id: str,
        conversation_id: str,
        workspace_id: str,
        owner_id: str,
        records: list[dict[str, Any]],
    ) -> None:
        with self.connection() as conn:
            for r in records:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO evidence_records(
                        evidence_id, request_id, conversation_id, workspace_id, owner_id,
                        agent_name, module_id, source_type, source_name, provider,
                        source_url, source_id, retrieved_at, published_at, claim,
                        excerpt, document_location_json, data_status, limitations,
                        confidence, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["evidence_id"],
                        request_id,
                        conversation_id,
                        workspace_id,
                        owner_id,
                        r["agent_name"],
                        r["module_id"],
                        r["source_type"],
                        r["source_name"],
                        r["provider"],
                        r.get("source_url"),
                        r.get("source_id"),
                        r["retrieved_at"],
                        r.get("published_at"),
                        r["claim"],
                        r["excerpt"],
                        json.dumps(r["document_location"]) if r.get("document_location") else None,
                        r["data_status"],
                        r["limitations"],
                        r.get("confidence", 0.75),
                        json.dumps(r.get("metadata", {})),
                    ),
                )

    def get_evidence_for_request(
        self, request_id: str, workspace_id: str, owner_id: str
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM evidence_records
                WHERE request_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (request_id, workspace_id, owner_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_agent_runs_for_request(
        self, request_id: str, workspace_id: str, owner_id: str
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agent_runs
                WHERE request_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (request_id, workspace_id, owner_id),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Reports & Telemetry ----

    def save_report(self, report: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO reports(
                    report_id, conversation_id, request_id, workspace_id, owner_id,
                    title, report_json, generated_file_key, version, generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["report_id"],
                    report["conversation_id"],
                    report["request_id"],
                    report["workspace_id"],
                    report["owner_id"],
                    report["title"],
                    json.dumps(report["report_payload"]),
                    report["generated_file_key"],
                    report["version"],
                    report["generated_at"],
                ),
            )

    def get_report(
        self, report_id: str, workspace_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM reports
                WHERE report_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (report_id, workspace_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def log_telemetry(
        self,
        request_id: str,
        workspace_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        # Never persist raw prompt text or sensitive excerpts in generic telemetry (PRD 11.3, 12.1)
        safe_payload = {
            k: v
            for k, v in payload.items()
            if k not in {"message", "prompt", "excerpt", "text", "raw_text"}
        }
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_events(request_id, workspace_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (request_id, workspace_id, event_type, json.dumps(safe_payload), utc_now_iso()),
            )
