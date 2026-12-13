"""PDF validation, extraction, OCR flagging, chunking, embedding, and scoped retrieval."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from ..config import Settings
from ..db import PharmaNexDB
from ..models import DocumentMetadata, DocumentPagePreview, DocumentStatus, utc_now_iso


_EMBEDDING_DIM = 128
_STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "of", "to", "in", "on", "with", "by",
    "is", "are", "was", "were", "be", "this", "that", "from", "as", "at", "it",
    "what", "which", "who", "when", "where", "how", "about", "into", "than",
}


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]{2,}", text.lower()) if t not in _STOPWORDS]


def embed_text(text: str, dim: int = _EMBEDDING_DIM) -> list[float]:
    """Deterministic lightweight dense vector embedding (unigrams + char 4-grams)."""
    vec = [0.0] * dim
    tokens = tokenize(text)
    if not tokens:
        return vec
    for tok in tokens:
        idx = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16) % dim
        vec[idx] += 1.0
        if len(tok) >= 4:
            for i in range(len(tok) - 3):
                gram = tok[i : i + 4]
                g_idx = int(hashlib.blake2b(gram.encode("utf-8"), digest_size=4).hexdigest(), 16) % dim
                vec[g_idx] += 0.35
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def detect_section_heading(page_text: str) -> str:
    for line in page_text.splitlines()[:8]:
        clean = line.strip()
        if 4 <= len(clean) <= 90 and (
            re.match(r"^(\d+(\.\d+)*\.?\s+|[A-Z][A-Za-z0-9\s\-/:,]{3,}$)", clean)
        ):
            return clean
    return "Body"


class PdfValidationError(ValueError):
    """Raised when an uploaded PDF violates type, size, encryption, or integrity rules."""


class PdfService:
    """Manages PDF upload validation, private storage, indexing, page preview, and deletion."""

    def __init__(self, db: PharmaNexDB, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _storage_path(self, workspace_id: str, document_id: str, ext: str = ".pdf") -> Path:
        ws_dir = self.settings.storage_dir / workspace_id
        ws_dir.mkdir(parents=True, exist_ok=True)
        return ws_dir / f"{document_id}{ext}"

    def validate_upload_bytes(self, filename: str, content_type: str | None, data: bytes) -> tuple[str, int]:
        lower = filename.lower()
        if len(data) == 0:
            raise PdfValidationError("Uploaded document is empty (0 bytes).")

        if len(data) > self.settings.max_pdf_bytes:
            mb = self.settings.max_pdf_bytes / (1024 * 1024)
            raise PdfValidationError(f"File exceeds maximum allowed size of {mb:.1f} MB.")

        if lower.endswith(".txt"):
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise PdfValidationError("TXT file must be valid UTF-8 text.") from exc
            return "text/plain", 1

        if lower.endswith(".docx"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    if "word/document.xml" not in zf.namelist():
                        raise PdfValidationError("Invalid DOCX archive: missing word/document.xml.")
            except PdfValidationError:
                raise
            except Exception as exc:
                raise PdfValidationError(f"Corrupt or unreadable DOCX file: {exc}") from exc
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 1

        if not lower.endswith(".pdf"):
            raise PdfValidationError("Unsupported file extension. Supported formats: .pdf, .txt, .docx.")

        reader = self.validate_pdf_bytes(filename, content_type, data)
        return "application/pdf", len(reader.pages)

    def validate_pdf_bytes(self, filename: str, content_type: str | None, data: bytes) -> PdfReader:
        if not filename.lower().endswith(".pdf"):
            raise PdfValidationError("Unsupported file extension. Only .pdf files are accepted in the MVP.")

        allowed_mimes = {"application/pdf", "application/x-pdf", "application/octet-stream", ""}
        if content_type and content_type.split(";")[0].strip().lower() not in allowed_mimes:
            raise PdfValidationError(f"Unsupported MIME type '{content_type}'. Expected application/pdf.")

        if len(data) == 0:
            raise PdfValidationError("Uploaded PDF is empty (0 bytes).")

        if len(data) > self.settings.max_pdf_bytes:
            mb = self.settings.max_pdf_bytes / (1024 * 1024)
            raise PdfValidationError(f"File exceeds maximum allowed size of {mb:.1f} MB.")

        if not data.lstrip().startswith(b"%PDF-"):
            raise PdfValidationError("Invalid file signature: file does not start with a %PDF- header.")

        # Basic active-script / launch action check (defense-in-depth malware screen)
        head_scan = data[:200_000]
        if b"/Launch" in head_scan or b"/EmbeddedFiles" in head_scan and b"/JS" in head_scan:
            raise PdfValidationError("PDF rejected by security screening (suspicious embedded script or launch action).")

        try:
            reader = PdfReader(io.BytesIO(data))
        except Exception as exc:
            raise PdfValidationError(f"Corrupt or unreadable PDF structure: {exc}") from exc

        if reader.is_encrypted:
            raise PdfValidationError("Password-protected or encrypted PDFs are not supported. Upload an unlocked PDF.")

        try:
            page_count = len(reader.pages)
        except Exception as exc:
            raise PdfValidationError(f"Failed to read PDF pages (corrupt document): {exc}") from exc

        if page_count == 0:
            raise PdfValidationError("PDF contains zero readable pages.")
        if page_count > self.settings.max_pdf_pages:
            raise PdfValidationError(
                f"PDF has {page_count} pages, exceeding the limit of {self.settings.max_pdf_pages} pages."
            )
        return reader

    def ingest_upload(
        self,
        workspace_id: str,
        owner_id: str,
        filename: str,
        content_type: str | None,
        data: bytes,
    ) -> DocumentMetadata:
        safe_name = Path(filename or "document.pdf").name
        mime_type, initial_pages = self.validate_upload_bytes(safe_name, content_type, data)
        ext = Path(safe_name).suffix.lower() or ".pdf"

        document_id = f"doc-{uuid.uuid4().hex[:12]}"
        checksum = hashlib.sha256(data).hexdigest()
        now = utc_now_iso()
        storage_path = self._storage_path(workspace_id, document_id, ext=ext)
        storage_path.write_bytes(data)
        storage_key = f"{workspace_id}/{document_id}{ext}"

        self.db.insert_document(
            {
                "document_id": document_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
                "filename": safe_name,
                "storage_key": storage_key,
                "checksum": checksum,
                "size_bytes": len(data),
                "page_count": initial_pages,
                "mime_type": mime_type,
                "ingestion_status": DocumentStatus.QUEUED.value,
                "ocr_status": "pending",
                "created_at": now,
                "updated_at": now,
            }
        )

        self.process_document(document_id=document_id, workspace_id=workspace_id, owner_id=owner_id)
        doc = self.db.get_document(document_id, workspace_id, owner_id)
        return self._row_to_metadata(doc)

    def process_document(self, document_id: str, workspace_id: str, owner_id: str) -> DocumentMetadata:
        doc = self.db.get_document(document_id, workspace_id, owner_id)
        if not doc:
            raise FileNotFoundError("Document not found in current workspace.")

        self.db.update_document_status(
            document_id, workspace_id, owner_id, ingestion_status=DocumentStatus.PROCESSING.value
        )

        storage_path = self.settings.storage_dir / doc["storage_key"]
        if not storage_path.exists():
            self.db.update_document_status(
                document_id,
                workspace_id,
                owner_id,
                ingestion_status=DocumentStatus.FAILED.value,
                error_message="Original PDF file missing from private storage.",
            )
            return self._row_to_metadata(self.db.get_document(document_id, workspace_id, owner_id))

        try:
            chunks: list[dict[str, Any]] = []
            ocr_pages = 0
            native_pages = 0
            chunk_order = 0

            if storage_path.suffix.lower() == ".txt":
                page_count = 1
                native_pages = 1
                text = storage_path.read_text(encoding="utf-8").strip()
                section = detect_section_heading(text)
                for seg in self._split_into_chunks(text, max_chars=750, overlap=120):
                    chunk_order += 1
                    chunk_id = f"chk-{document_id[-6:]}-1-{chunk_order}"
                    chunks.append(
                        {
                            "chunk_id": chunk_id,
                            "page_number": 1,
                            "page_range": "1",
                            "section": section,
                            "chunk_order": chunk_order,
                            "text": seg,
                            "embedding": embed_text(seg),
                            "extraction_method": "native_text",
                            "ocr_status": "native_verified",
                            "source_location": {
                                "document_id": document_id,
                                "filename": doc["filename"],
                                "page_number": 1,
                                "page_range": "1",
                                "section": section,
                                "chunk_id": chunk_id,
                                "extraction_method": "native_text",
                                "ocr_status": "native_verified",
                            },
                        }
                    )
            elif storage_path.suffix.lower() == ".docx":
                page_count = 1
                native_pages = 1
                with zipfile.ZipFile(storage_path) as zf:
                    xml_bytes = zf.read("word/document.xml")
                root = ET.fromstring(xml_bytes)
                paras = [
                    "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
                    for p in root.iter()
                    if p.tag.endswith("}p")
                ]
                text = "\n".join(p for p in paras if p.strip()).strip()
                section = detect_section_heading(text)
                for seg in self._split_into_chunks(text, max_chars=750, overlap=120):
                    chunk_order += 1
                    chunk_id = f"chk-{document_id[-6:]}-1-{chunk_order}"
                    chunks.append(
                        {
                            "chunk_id": chunk_id,
                            "page_number": 1,
                            "page_range": "1",
                            "section": section,
                            "chunk_order": chunk_order,
                            "text": seg,
                            "embedding": embed_text(seg),
                            "extraction_method": "docx_xml",
                            "ocr_status": "native_verified",
                            "source_location": {
                                "document_id": document_id,
                                "filename": doc["filename"],
                                "page_number": 1,
                                "page_range": "1",
                                "section": section,
                                "chunk_id": chunk_id,
                                "extraction_method": "docx_xml",
                                "ocr_status": "native_verified",
                            },
                        }
                    )
            else:
                reader = PdfReader(str(storage_path))
                page_count = len(reader.pages)

                for idx, page in enumerate(reader.pages):
                    page_num = idx + 1
                    raw_text = (page.extract_text() or "").strip()
                    non_ws = len(re.sub(r"\s+", "", raw_text))

                    if non_ws >= 25:
                        native_pages += 1
                        extraction_method = "native_text"
                        ocr_status = "native_verified"
                        page_text = raw_text
                    else:
                        ocr_pages += 1
                        ocr_text, ocr_ok = self._attempt_ocr(storage_path, page_num)
                        if ocr_ok and len(ocr_text.strip()) >= 15:
                            extraction_method = "ocr"
                            ocr_status = "ocr_extracted"
                            page_text = ocr_text.strip()
                        else:
                            extraction_method = "ocr_fallback"
                            ocr_status = "low_confidence_or_scanned"
                            page_text = (
                                f"[Page {page_num} appears scanned or image-only with limited selectable text; "
                                "OCR confidence is low or unavailable in this environment. Manual visual verification recommended.]"
                            )

                    section = detect_section_heading(page_text)
                    for seg in self._split_into_chunks(page_text, max_chars=750, overlap=120):
                        chunk_order += 1
                        chunk_id = f"chk-{document_id[-6:]}-{page_num}-{chunk_order}"
                        chunks.append(
                            {
                                "chunk_id": chunk_id,
                                "page_number": page_num,
                                "page_range": f"{page_num}",
                                "section": section,
                                "chunk_order": chunk_order,
                                "text": seg,
                                "embedding": embed_text(seg),
                                "extraction_method": extraction_method,
                                "ocr_status": ocr_status,
                                "source_location": {
                                    "document_id": document_id,
                                    "filename": doc["filename"],
                                    "page_number": page_num,
                                    "page_range": str(page_num),
                                    "section": section,
                                    "chunk_id": chunk_id,
                                    "extraction_method": extraction_method,
                                    "ocr_status": ocr_status,
                                },
                            }
                        )

            overall_ocr = (
                "not_required"
                if ocr_pages == 0
                else ("ocr_applied_or_flagged" if native_pages > 0 else "scanned_low_confidence")
            )
            self.db.replace_document_chunks(document_id, workspace_id, owner_id, chunks)
            self.db.update_document_status(
                document_id,
                workspace_id,
                owner_id,
                ingestion_status=DocumentStatus.INDEXED.value,
                page_count=page_count,
                ocr_status=overall_ocr,
                ocr_pages=ocr_pages,
                native_pages=native_pages,
                error_message=None,
            )
        except Exception as exc:
            self.db.update_document_status(
                document_id,
                workspace_id,
                owner_id,
                ingestion_status=DocumentStatus.FAILED.value,
                error_message=f"Extraction/indexing failed: {exc}",
            )

        return self._row_to_metadata(self.db.get_document(document_id, workspace_id, owner_id))

    def _attempt_ocr(self, pdf_path: Path, page_number: int) -> tuple[str, bool]:
        """Optional OCR hook using RapidOCR or pytesseract when installed on the host."""
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
            from pdf2image import convert_from_path  # type: ignore

            images = convert_from_path(str(pdf_path), first_page=page_number, last_page=page_number, dpi=150)
            if images:
                import numpy as np  # type: ignore

                ocr = RapidOCR()
                result, _ = ocr(np.array(images[0]))
                if result:
                    text = "\n".join(line[1] for line in result if len(line) >= 2)
                    if text.strip():
                        return text, True
        except Exception:
            pass

        try:
            import pytesseract  # type: ignore
            from pdf2image import convert_from_path  # type: ignore

            images = convert_from_path(str(pdf_path), first_page=page_number, last_page=page_number, dpi=150)
            if not images:
                return "", False
            text = pytesseract.image_to_string(images[0])
            return text or "", bool(text and text.strip())
        except Exception:
            return "", False

    def _split_into_chunks(self, text: str, max_chars: int = 750, overlap: int = 120) -> list[str]:
        cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
        if not cleaned:
            return []
        if len(cleaned) <= max_chars:
            return [cleaned]
        chunks: list[str] = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + max_chars)
            if end < len(cleaned):
                split_pos = cleaned.rfind("\n", start + max_chars // 2, end)
                if split_pos == -1:
                    split_pos = cleaned.rfind(". ", start + max_chars // 2, end)
                if split_pos != -1 and split_pos > start:
                    end = split_pos + 1
            part = cleaned[start:end].strip()
            if part:
                chunks.append(part)
            if end >= len(cleaned):
                break
            start = max(0, end - overlap)
        return chunks

    def search_chunks(
        self,
        workspace_id: str,
        owner_id: str,
        query: str,
        document_ids: list[str] | None = None,
        top_k: int = 6,
    ) -> list[dict[str, Any]]:
        rows = self.db.get_scoped_chunks(workspace_id, owner_id, document_ids=document_ids or None)
        if not rows:
            return []

        q_vec = embed_text(query)
        q_tokens = set(tokenize(query))
        q_lower = query.lower()

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            c_vec = json.loads(row["embedding_json"])
            sem_score = cosine_similarity(q_vec, c_vec)
            c_tokens = set(tokenize(row["text"]))
            overlap_score = (len(q_tokens & c_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0
            phrase_boost = 0.25 if (len(q_lower) >= 5 and q_lower in row["text"].lower()) else 0.0
            # Small baseline so explicit doc-summary prompts with selected docs still retrieve top chunks
            total_score = (0.55 * sem_score) + (0.40 * overlap_score) + phrase_boost
            if total_score == 0.0 and document_ids:
                total_score = 0.05 / (1 + row["chunk_order"])
            scored.append((total_score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, row in scored[:top_k]:
            if score <= 0.0 and not document_ids:
                continue
            results.append(
                {
                    "chunk_id": row["chunk_id"],
                    "document_id": row["document_id"],
                    "filename": row["filename"],
                    "page_number": row["page_number"],
                    "page_range": row["page_range"],
                    "section": row["section"],
                    "text": row["text"],
                    "extraction_method": row["extraction_method"],
                    "ocr_status": row["ocr_status"],
                    "score": round(score, 4),
                    "source_location": json.loads(row["source_location_json"]),
                }
            )
        return results

    def get_page_preview(
        self, document_id: str, page_number: int, workspace_id: str, owner_id: str
    ) -> DocumentPagePreview | None:
        doc = self.db.get_document(document_id, workspace_id, owner_id)
        if not doc:
            return None
        chunks = self.db.get_scoped_chunks(workspace_id, owner_id, document_ids=[document_id])
        page_chunks = [c for c in chunks if c["page_number"] == page_number]
        if page_chunks:
            text = "\n\n".join(c["text"] for c in page_chunks)
            method = page_chunks[0]["extraction_method"]
            ocr_status = page_chunks[0]["ocr_status"]
        else:
            text = "No indexed text found on this page."
            method = "unknown"
            ocr_status = doc["ocr_status"]
        return DocumentPagePreview(
            document_id=document_id,
            filename=doc["filename"],
            page_number=page_number,
            page_count=doc["page_count"],
            extraction_method=method,
            ocr_status=ocr_status,
            text=text,
        )

    def get_file_path(self, document_id: str, workspace_id: str, owner_id: str) -> tuple[Path, str] | None:
        doc = self.db.get_document(document_id, workspace_id, owner_id)
        if not doc:
            return None
        path = self.settings.storage_dir / doc["storage_key"]
        if not path.exists():
            return None
        return path, doc["filename"]

    def delete_document(self, document_id: str, workspace_id: str, owner_id: str) -> bool:
        deleted = self.db.delete_document(document_id, workspace_id, owner_id)
        if not deleted:
            return False
        storage_path = self.settings.storage_dir / deleted["storage_key"]
        if storage_path.exists():
            try:
                storage_path.unlink()
            except OSError:
                pass
        return True

    def list_documents(self, workspace_id: str, owner_id: str) -> list[DocumentMetadata]:
        return [self._row_to_metadata(r) for r in self.db.list_documents(workspace_id, owner_id)]

    def get_document_metadata(
        self, document_id: str, workspace_id: str, owner_id: str
    ) -> DocumentMetadata | None:
        row = self.db.get_document(document_id, workspace_id, owner_id)
        return self._row_to_metadata(row) if row else None

    def _row_to_metadata(self, row: dict[str, Any]) -> DocumentMetadata:
        return DocumentMetadata(
            document_id=row["document_id"],
            workspace_id=row["workspace_id"],
            owner_id=row["owner_id"],
            filename=row["filename"],
            checksum=row["checksum"],
            size_bytes=row["size_bytes"],
            page_count=row["page_count"],
            mime_type=row["mime_type"],
            ingestion_status=DocumentStatus(row["ingestion_status"]),
            ocr_status=row["ocr_status"],
            ocr_pages=row["ocr_pages"],
            native_pages=row["native_pages"],
            chunk_count=row.get("chunk_count", 0),
            error_message=row.get("error_message"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
