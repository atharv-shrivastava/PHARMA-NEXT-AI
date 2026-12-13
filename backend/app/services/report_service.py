"""Structured research report builder and branded PDF exporter (PRD Section 9.3)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..config import Settings
from ..db import PharmaNexDB
from ..models import ReportDetail, utc_now_iso


class ReportService:
    """Builds in-app and PDF reports directly from persisted request evidence records."""

    def __init__(self, db: PharmaNexDB, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def generate_report(
        self,
        request_id: str,
        conversation_id: str,
        workspace_id: str,
        owner_id: str,
        title: str | None = None,
    ) -> ReportDetail:
        conv, messages = self.db.get_conversation_messages(conversation_id, workspace_id, owner_id)
        if conv is None:
            raise PermissionError("Conversation not found in current workspace.")

        evidence_rows = self.db.get_evidence_for_request(request_id, workspace_id, owner_id)
        agent_runs = self.db.get_agent_runs_for_request(request_id, workspace_id, owner_id)

        user_msg = next(
            (m for m in messages if m["request_id"] == request_id and m["role"] == "user"),
            None,
        )
        assistant_msg = next(
            (m for m in messages if m["request_id"] == request_id and m["role"] == "assistant"),
            None,
        )
        if not assistant_msg and not evidence_rows and not agent_runs:
            raise ValueError(f"No completed research data found for request '{request_id}'.")

        meta = json.loads(assistant_msg["metadata_json"]) if assistant_msg else {}
        question = user_msg["content"] if user_msg else "PharmaNex Research Investigation"
        compound_name = conv.get("selected_compound_name") or "General / Multi-compound"
        compound_id = conv.get("selected_compound_id")

        report_id = f"rep-{uuid.uuid4().hex[:10]}"
        generated_at = utc_now_iso()
        resolved_title = title or f"PharmaNex Research Report — {compound_name}"

        findings_by_domain: dict[str, list[dict[str, Any]]] = {}
        evidence_table: list[dict[str, Any]] = []
        mock_warnings: list[str] = list(meta.get("mock_warnings", []))

        for row in evidence_rows:
            doc_loc = json.loads(row["document_location_json"]) if row["document_location_json"] else None
            domain = row["module_id"]
            citation_ref = row["source_id"] or row["source_url"] or (
                f"{doc_loc['filename']} (p. {doc_loc['page_number']})" if doc_loc else row["source_name"]
            )
            item = {
                "evidence_id": row["evidence_id"],
                "source_name": row["source_name"],
                "provider": row["provider"],
                "citation": citation_ref,
                "source_url": row["source_url"],
                "data_status": row["data_status"],
                "published_at": row["published_at"] or "Unspecified",
                "retrieved_at": row["retrieved_at"],
                "claim": row["claim"],
                "excerpt": row["excerpt"],
                "limitations": row["limitations"],
                "document_location": doc_loc,
            }
            findings_by_domain.setdefault(domain, []).append(item)
            evidence_table.append(item)

        scope_and_sources = [
            {
                "agent_name": run["agent_name"],
                "module_id": run["module_id"],
                "status": run["status"],
                "duration_ms": run["duration_ms"],
                "source_count": run["source_count"],
                "error": run["error"],
            }
            for run in agent_runs
        ]

        summary_text = meta.get("summary") or (
            assistant_msg["content"][:900] if assistant_msg else "No summary available."
        )
        conflicts = meta.get("conflicts", [])
        limitations_and_gaps = list(meta.get("gaps", []))
        if not limitations_and_gaps:
            limitations_and_gaps.append(
                "Research-support synthesis only; verify primary records and consult qualified scientific/clinical reviewers."
            )

        report = ReportDetail(
            report_id=report_id,
            conversation_id=conversation_id,
            request_id=request_id,
            title=resolved_title,
            question=question,
            compound_context={
                "compound_id": compound_id,
                "compound_name": compound_name,
            },
            executive_summary=summary_text,
            scope_and_sources=scope_and_sources,
            findings_by_domain=findings_by_domain,
            evidence_table=evidence_table,
            conflicts=conflicts,
            limitations_and_gaps=limitations_and_gaps,
            mock_warnings=mock_warnings,
            version="1.0",
            generated_at=generated_at,
            pdf_url=f"/api/reports/{report_id}/pdf",
        )

        pdf_rel_key = f"{workspace_id}/{report_id}.pdf"
        pdf_path = self.settings.report_dir / pdf_rel_key
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        self._render_pdf(report, pdf_path)

        self.db.save_report(
            {
                "report_id": report_id,
                "conversation_id": conversation_id,
                "request_id": request_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
                "title": resolved_title,
                "report_payload": report.model_dump(),
                "generated_file_key": pdf_rel_key,
                "version": "1.0",
                "generated_at": generated_at,
            }
        )
        return report

    def get_report(self, report_id: str, workspace_id: str, owner_id: str) -> ReportDetail | None:
        row = self.db.get_report(report_id, workspace_id, owner_id)
        if not row:
            return None
        return ReportDetail.model_validate(json.loads(row["report_json"]))

    def get_report_pdf_path(
        self, report_id: str, workspace_id: str, owner_id: str
    ) -> tuple[Path, str] | None:
        row = self.db.get_report(report_id, workspace_id, owner_id)
        if not row:
            return None
        path = self.settings.report_dir / row["generated_file_key"]
        if not path.exists():
            return None
        return path, f"PharmaNex_Report_{report_id}.pdf"

    def _render_pdf(self, report: ReportDetail, output_path: Path) -> None:
        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=letter,
            rightMargin=44,
            leftMargin=44,
            topMargin=44,
            bottomMargin=44,
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "PharmaTitle",
            parent=styles["Heading1"],
            fontSize=16,
            textColor=colors.HexColor("#0F3D4C"),
            spaceAfter=6,
        )
        h2_style = ParagraphStyle(
            "PharmaH2",
            parent=styles["Heading2"],
            fontSize=12,
            textColor=colors.HexColor("#0F6C6E"),
            spaceBefore=12,
            spaceAfter=4,
        )
        body_style = ParagraphStyle(
            "PharmaBody",
            parent=styles["BodyText"],
            fontSize=9.5,
            leading=13,
        )
        warn_style = ParagraphStyle(
            "PharmaWarn",
            parent=styles["BodyText"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#92400E"),
            backColor=colors.HexColor("#FEF3C7"),
            borderPadding=6,
        )

        def esc(val: str) -> str:
            return (
                str(val)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )

        story: list[Any] = [
            Paragraph(esc(report.title), title_style),
            Paragraph(
                f"<b>Report ID:</b> {esc(report.report_id)} &nbsp;|&nbsp; "
                f"<b>Version:</b> {esc(report.version)} &nbsp;|&nbsp; "
                f"<b>Generated:</b> {esc(report.generated_at[:19])} UTC",
                body_style,
            ),
            Spacer(1, 8),
            Paragraph(
                f"<b>Compound Context:</b> {esc(report.compound_context.get('compound_name', 'N/A'))}<br/>"
                f"<b>Research Question:</b> {esc(report.question)}",
                body_style,
            ),
        ]

        if report.mock_warnings:
            story.append(Spacer(1, 8))
            story.append(
                Paragraph(
                    "<b>SAMPLE / MOCK DATA NOTICE:</b> " + esc(" ".join(report.mock_warnings)),
                    warn_style,
                )
            )

        story.append(Paragraph("Executive Summary", h2_style))
        story.append(Paragraph(esc(report.executive_summary).replace("\n", "<br/>"), body_style))

        story.append(Paragraph("Scope &amp; Agents Executed", h2_style))
        scope_rows = [["Agent", "Module", "Status", "Records", "Duration (ms)"]]
        for s in report.scope_and_sources:
            scope_rows.append(
                [
                    esc(s["agent_name"]),
                    esc(s["module_id"]),
                    esc(s["status"]),
                    str(s["source_count"]),
                    str(s["duration_ms"]),
                ]
            )
        scope_table = Table(scope_rows, colWidths=[145, 100, 80, 65, 90])
        scope_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F3D4C")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ]
            )
        )
        story.append(scope_table)

        if report.conflicts:
            story.append(Paragraph("Conflicts &amp; Divergent Signals", h2_style))
            for c in report.conflicts:
                story.append(
                    Paragraph(
                        f"<b>{esc(c.get('topic', 'Conflict'))}:</b> {esc(c.get('description', ''))}",
                        body_style,
                    )
                )

        if report.evidence_table:
            story.append(Paragraph("Evidence Table &amp; Citations", h2_style))
            ev_rows = [["Source / Citation", "Trust", "Published", "Claim / Finding"]]
            for ev in report.evidence_table[:25]:
                ev_rows.append(
                    [
                        Paragraph(esc(str(ev["citation"])[:70]), body_style),
                        Paragraph(esc(str(ev["data_status"]).upper()), body_style),
                        Paragraph(esc(str(ev["published_at"])[:16]), body_style),
                        Paragraph(esc(str(ev["claim"])[:160]), body_style),
                    ]
                )
            ev_table = Table(ev_rows, colWidths=[125, 65, 75, 245])
            ev_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F6C6E")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ]
                )
            )
            story.append(ev_table)

        story.append(Paragraph("Limitations, Gaps &amp; Disclaimer", h2_style))
        for g in report.limitations_and_gaps:
            story.append(Paragraph(f"• {esc(g)}", body_style))

        doc.build(story)
