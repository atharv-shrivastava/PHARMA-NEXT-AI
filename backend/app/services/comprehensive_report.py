"""Automated 15-Section + Appendix Professional PDF Report Generator with TOC & Data Charts."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Circle, Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from ..config import Settings
from ..db import PharmaNexDB
from ..models import UserContext, utc_now_iso


def _human_label(val: Any) -> str:
    mapping = {
        "answered": "Answered",
        "partially_answered": "Partially Answered",
        "insufficient_evidence": "Insufficient Evidence",
        "unavailable": "Source Unavailable",
        "failed": "Retrieval Failed",
        "completed": "Completed",
        "timeout": "Timed Out",
        "high": "High Confidence",
        "medium": "Moderate Confidence",
        "low": "Low Confidence",
    }
    raw = str(val or "")
    return mapping.get(raw.lower(), raw.replace("_", " ").title())


def _esc(val: Any) -> str:
    return (
        str(val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _draw_2d_molecule_diagram(structure: dict[str, Any] | None) -> Drawing | None:
    if not structure or not structure.get("atoms"):
        return None
    atoms = structure["atoms"]
    bonds = structure.get("bonds", [])
    xs = [a["x"] for a in atoms]
    ys = [a["y"] for a in atoms]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(0.5, max_x - min_x)
    span_y = max(0.5, max_y - min_y)

    w, h = 300, 175
    pad = 28
    scale = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)
    cx = (min_x + max_x) / 2
    cy = (min_y + max_y) / 2

    def map_pt(ax: float, ay: float) -> tuple[float, float]:
        return (w / 2 + (ax - cx) * scale, h / 2 + (ay - cy) * scale)

    drawing = Drawing(w, h)
    pos_map = {a["id"]: map_pt(a["x"], a["y"]) for a in atoms}

    for b in bonds:
        p1 = pos_map.get(b["from_atom"])
        p2 = pos_map.get(b["to_atom"])
        if not p1 or not p2:
            continue
        drawing.add(
            Line(
                p1[0],
                p1[1],
                p2[0],
                p2[1],
                strokeColor=colors.HexColor("#334155"),
                strokeWidth=1.8 if b.get("order", 1) >= 2 else 1.3,
            )
        )

    el_colors = {
        "C": colors.HexColor("#475569"),
        "N": colors.HexColor("#2563EB"),
        "O": colors.HexColor("#DC2626"),
        "Cl": colors.HexColor("#16A34A"),
        "S": colors.HexColor("#CA8A04"),
        "F": colors.HexColor("#65A30D"),
    }
    for a in atoms:
        px, py = pos_map[a["id"]]
        col = el_colors.get(a["element"], colors.HexColor("#64748B"))
        drawing.add(Circle(px, py, 8.5, fillColor=col, strokeColor=colors.white, strokeWidth=0.8))
        drawing.add(String(px - 3, py - 2.5, a["element"], fontSize=6.5, fillColor=colors.white))

    return drawing


def _build_bar_chart(title: str, labels: list[str], values: list[int], bar_color: str) -> Drawing | None:
    if not labels or not values or sum(values) == 0:
        return None
    d = Drawing(460, 165)
    d.add(String(12, 148, title, fontSize=8.5, fillColor=colors.HexColor("#0F172A")))
    bc = VerticalBarChart()
    bc.x = 42
    bc.y = 32
    bc.height = 102
    bc.width = 400
    bc.data = [values]
    bc.strokeColor = colors.HexColor("#CBD5E1")
    bc.valueAxis.valueMin = 0
    bc.valueAxis.valueMax = max(values) + 1
    bc.valueAxis.valueStep = max(1, (max(values) + 1) // 4)
    bc.categoryAxis.categoryNames = [lbl[:16] for lbl in labels]
    bc.categoryAxis.labels.fontSize = 7
    bc.valueAxis.labels.fontSize = 7
    bc.bars[0].fillColor = colors.HexColor(bar_color)
    d.add(bc)
    return d


class _PharmaNexDocTemplate(BaseDocTemplate):
    """DocTemplate supporting automatic TOC page numbering + headers/footers."""

    def __init__(self, filename: str, compound_name: str, research_id: str, report_id: str, **kwargs: Any) -> None:
        super().__init__(filename, **kwargs)
        self.compound_name = compound_name
        self.research_id = research_id
        self.report_id = report_id
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="normal")
        template = PageTemplate(id="main", frames=[frame], onPage=self._draw_chrome)
        self.addPageTemplates([template])

    def _draw_chrome(self, canvas_obj: Any, doc_obj: Any) -> None:
        if doc_obj.page == 1:
            return
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 7.8)
        canvas_obj.setFillColor(colors.HexColor("#64748B"))
        canvas_obj.drawString(
            44,
            758,
            f"PharmaNex AI Intelligence Report  |  {self.compound_name}  |  Research ID: {self.research_id}",
        )
        canvas_obj.line(44, 752, 568, 752)
        canvas_obj.line(44, 38, 568, 38)
        canvas_obj.drawString(44, 26, f"Report {self.report_id}  |  Evidence-Grounded Research Synthesis (Not Medical Advice)")
        canvas_obj.drawRightString(568, 26, f"Page {doc_obj.page}")
        canvas_obj.restoreState()

    def afterFlowable(self, flowable: Any) -> None:
        if isinstance(flowable, Paragraph):
            style_name = flowable.style.name
            text = flowable.getPlainText()
            if style_name == "PH_H1":
                self.notify("TOCEntry", (0, text, self.page))
            elif style_name == "PH_H2":
                self.notify("TOCEntry", (1, text, self.page))


class ComprehensiveReportService:
    """Generates, stores, lists, and exports full 15-section + Appendix PDF reports."""

    def __init__(self, db: PharmaNexDB, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def generate_from_research_run(
        self,
        research_run: dict[str, Any],
        user: UserContext,
    ) -> dict[str, Any]:
        research_id = research_run["research_id"]
        compound_name = research_run["compound_name"]
        questions = research_run["questions"]
        bundle = research_run.get("bundle", {})
        structure = bundle.get("structure")
        enrichment = bundle.get("enrichment", {})
        agent_runs = bundle.get("agent_runs", [])
        evidence = bundle.get("evidence", [])
        conflicts = bundle.get("conflicts", [])
        gaps = bundle.get("gaps", [])

        report_id = f"rep-{uuid.uuid4().hex[:10]}"
        generated_at = utc_now_iso()
        title = f"PharmaNex Comprehensive Intelligence Report — {compound_name}"

        pdf_rel_key = f"{user.workspace_id}/{report_id}.pdf"
        pdf_path = self.settings.report_dir / pdf_rel_key
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

        self._render_full_pdf(
            output_path=pdf_path,
            report_id=report_id,
            research_id=research_id,
            title=title,
            compound_name=compound_name,
            generated_at=generated_at,
            structure=structure,
            enrichment=enrichment,
            questions=questions,
            agent_runs=agent_runs,
            evidence=evidence,
            conflicts=conflicts,
            gaps=gaps,
        )

        payload = {
            "report_id": report_id,
            "research_id": research_id,
            "compound_id": research_run.get("compound_id"),
            "compound_name": compound_name,
            "title": title,
            "question_count": len(questions),
            "evidence_count": len(evidence),
            "generated_at": generated_at,
            "version": "1.0",
            "download_url": f"/api/reports/{report_id}/download",
        }

        self.db.save_report(
            {
                "report_id": report_id,
                "conversation_id": research_id,
                "request_id": research_id,
                "workspace_id": user.workspace_id,
                "owner_id": user.user_id,
                "title": title,
                "report_payload": payload,
                "generated_file_key": pdf_rel_key,
                "version": "1.0",
                "generated_at": generated_at,
            }
        )
        return payload

    def list_reports(self, user: UserContext) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT report_id, title, version, generated_at, report_json
                FROM reports
                WHERE workspace_id = ? AND owner_id = ?
                ORDER BY generated_at DESC
                """,
                (user.workspace_id, user.user_id),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                data = json.loads(r["report_json"])
                data.setdefault("report_id", r["report_id"])
                data.setdefault("title", r["title"])
                data.setdefault("generated_at", r["generated_at"])
                out.append(data)
            return out

    def delete_report(self, report_id: str, user: UserContext) -> bool:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT generated_file_key FROM reports WHERE report_id = ? AND workspace_id = ? AND owner_id = ?",
                (report_id, user.workspace_id, user.user_id),
            ).fetchone()
            if not row:
                return False
            conn.execute(
                "DELETE FROM reports WHERE report_id = ? AND workspace_id = ? AND owner_id = ?",
                (report_id, user.workspace_id, user.user_id),
            )
        pdf_path = self.settings.report_dir / row["generated_file_key"]
        if pdf_path.exists():
            try:
                pdf_path.unlink()
            except OSError:
                pass
        return True

    def _render_full_pdf(
        self,
        output_path: Path,
        report_id: str,
        research_id: str,
        title: str,
        compound_name: str,
        generated_at: str,
        structure: dict[str, Any] | None,
        enrichment: dict[str, Any],
        questions: list[dict[str, Any]],
        agent_runs: list[dict[str, Any]],
        evidence: list[dict[str, Any]],
        conflicts: list[dict[str, Any]],
        gaps: list[str],
    ) -> None:
        doc = _PharmaNexDocTemplate(
            str(output_path),
            compound_name=compound_name,
            research_id=research_id,
            report_id=report_id,
            pagesize=letter,
            rightMargin=44,
            leftMargin=44,
            topMargin=56,
            bottomMargin=50,
        )
        styles = getSampleStyleSheet()
        cover_kicker = ParagraphStyle("PH_Kicker", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#0D9488"), spaceAfter=6)
        cover_title = ParagraphStyle("PH_Cover", parent=styles["Heading1"], fontSize=22, leading=27, textColor=colors.HexColor("#0F172A"), spaceAfter=12)
        h1 = ParagraphStyle("PH_H1", parent=styles["Heading1"], fontSize=13.5, leading=17, textColor=colors.HexColor("#0F766E"), spaceBefore=14, spaceAfter=6)
        h2 = ParagraphStyle("PH_H2", parent=styles["Heading2"], fontSize=10.5, leading=14, textColor=colors.HexColor("#1E293B"), spaceBefore=8, spaceAfter=3)
        body = ParagraphStyle("PH_Body", parent=styles["BodyText"], fontSize=9, leading=13, textColor=colors.HexColor("#1E293B"), spaceAfter=4)
        small = ParagraphStyle("PH_Small", parent=styles["BodyText"], fontSize=8, leading=11, textColor=colors.HexColor("#334155"), spaceAfter=3)
        disclaimer_style = ParagraphStyle(
            "PH_Disc",
            parent=styles["BodyText"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#92400E"),
            backColor=colors.HexColor("#FEF3C7"),
            borderPadding=6,
            spaceAfter=6,
        )

        story: list[Any] = []

        # ---- COVER PAGE ----
        story.append(Spacer(1, 30))
        story.append(Paragraph("PHARMANEX AI  •  PHARMACEUTICAL RESEARCH LABORATORY", cover_kicker))
        story.append(Paragraph(_esc(title), cover_title))

        formula = (structure or {}).get("formula", "N/A")
        mw = (structure or {}).get("molecular_weight", "N/A")
        cid = (structure or {}).get("pubchem_cid", "N/A")
        cover_meta = [
            ["Compound Name", _esc(compound_name)],
            ["Molecular Formula", _esc(formula)],
            ["Molecular Weight", f"{_esc(mw)} g/mol"],
            ["PubChem CID", _esc(cid)],
            ["Research ID", _esc(research_id)],
            ["Report ID", _esc(report_id)],
            ["Generated At", f"{_esc(generated_at[:19])} UTC"],
            ["Questions Covered", f"{len(questions)} (All selected & custom included)"],
        ]
        cover_tbl = Table(cover_meta, colWidths=[145, 365])
        cover_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(cover_tbl)
        story.append(Spacer(1, 18))

        mol_drawing = _draw_2d_molecule_diagram(structure)
        if mol_drawing:
            story.append(mol_drawing)
            story.append(Paragraph(f"<i>Validated Structure Projection — {_esc((structure or {}).get('structure_source', ''))}</i>", small))
        else:
            story.append(Paragraph("<i>3D/2D coordinate projection unavailable for this compound in current retrieval.</i>", small))

        story.append(Spacer(1, 18))
        story.append(
            Paragraph(
                "<b>Evidence Integrity Notice:</b> All findings in this report are grounded in retrieved external APIs, "
                "workspace documents, or explicitly labelled preliminary assessments. Unanswered questions and unavailable sources "
                "are transparently documented rather than filled with fabricated claims.",
                disclaimer_style,
            )
        )
        story.append(PageBreak())

        # ---- TABLE OF CONTENTS (Automatic Page Numbers via multiBuild) ----
        story.append(Paragraph("Table of Contents", ParagraphStyle("PH_TOC_Title", parent=h1)))
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle(fontName="Helvetica-Bold", fontSize=9.5, name="TOCHeading1", leftIndent=0, firstLineIndent=0, spaceBefore=3, leading=12),
            ParagraphStyle(fontName="Helvetica", fontSize=8.5, name="TOCHeading2", leftIndent=14, firstLineIndent=0, spaceBefore=1, leading=11),
        ]
        story.append(toc)
        story.append(PageBreak())

        # ---- 1. EXECUTIVE SUMMARY ----
        predefined_qs = [q for q in questions if q.get("question_type") == "predefined"]
        custom_qs = [q for q in questions if q.get("question_type") == "user_added"]
        answered_cnt = sum(1 for q in questions if q.get("execution_status") == "answered")
        partial_cnt = sum(1 for q in questions if q.get("execution_status") == "partially_answered")
        unans_cnt = len(questions) - answered_cnt - partial_cnt

        story.append(Paragraph("1. Executive Summary", h1))
        story.append(
            Paragraph(
                f"<b>Research Objective:</b> Conduct a multi-agent, source-grounded pharmaceutical investigation of "
                f"<b>{_esc(compound_name)}</b> across clinical trials, scientific literature, safety/regulatory records, "
                f"patents, market intelligence, supply chain signals, and workspace documents.<br/>"
                f"<b>Coverage Summary:</b> {len(questions)} total questions evaluated ({len(predefined_qs)} predefined, {len(custom_qs)} user-added): "
                f"<b>{answered_cnt}</b> answered directly, <b>{partial_cnt}</b> partially answered, and <b>{unans_cnt}</b> marked insufficient/unavailable. "
                f"Total normalized evidence records collected: <b>{len(evidence)}</b>.",
                body,
            )
        )
        if gaps:
            story.append(Paragraph("<b>Key Evidence Gaps &amp; Limitations:</b> " + _esc(" | ".join(gaps[:3])), small))

        # ---- 2. COMPOUND PROFILE & MOLECULAR INTELLIGENCE ----
        story.append(Paragraph("2. Compound Profile &amp; Molecular Intelligence", h1))
        rx = enrichment.get("rxnorm") or {}
        chembl = enrichment.get("chembl") or {}
        ot = enrichment.get("opentargets") or {}
        uni = enrichment.get("uniprot") or {}
        pdb = enrichment.get("rcsb_pdb") or []
        af = enrichment.get("alphafold") or {}

        prof_rows = [
            ["Canonical Name", _esc((structure or {}).get("canonical_name", compound_name))],
            ["Formula / MW", f"{_esc(formula)} / {_esc(mw)} g/mol"],
            ["Canonical SMILES", _esc((structure or {}).get("smiles", "Unavailable"))],
            ["InChIKey", _esc((structure or {}).get("inchi_key", "Unavailable"))],
            ["RxNorm RxCUI / Classes", f"RxCUI {_esc(rx.get('rxcui', 'N/A'))} | {_esc(', '.join(rx.get('drug_classes') or []) or 'None')}"],
            ["ChEMBL ID / Max Phase", f"{_esc(chembl.get('chembl_id', 'N/A'))} | Max Clinical Phase: {_esc(chembl.get('max_phase', 'N/A'))}"],
            ["Primary Targets (Open Targets / UniProt)", _esc(", ".join(f"{t.get('symbol')} ({t.get('mechanism')})" for t in (ot.get("targets") or [])[:4]) or "None retrieved")],
        ]
        if uni:
            prof_rows.append(["UniProt Target Detail", f"{_esc(uni.get('accession'))} ({_esc(uni.get('protein_name'))}): {_esc(uni.get('function_summary'))}"])
        prof_tbl = Table(prof_rows, colWidths=[150, 360])
        prof_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(prof_tbl)
        story.append(Spacer(1, 6))

        if chembl.get("activities"):
            story.append(Paragraph("ChEMBL Experimental Bioactivity Records (In-Vitro != Clinical Efficacy)", h2))
            act_rows = [["Assay ID", "Target", "Type", "Value & Units", "Organism"]]
            for a in chembl["activities"][:6]:
                act_rows.append(
                    [
                        _esc(a.get("assay_chembl_id")),
                        Paragraph(_esc(a.get("target_pref_name")), small),
                        _esc(a.get("standard_type")),
                        f"{_esc(a.get('standard_value'))} {_esc(a.get('standard_units') or '')}",
                        _esc(a.get("target_organism") or "N/A"),
                    ]
                )
            act_tbl = Table(act_rows, colWidths=[85, 165, 65, 95, 100])
            act_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                    ]
                )
            )
            story.append(act_tbl)

        if pdb or af:
            story.append(Paragraph("Protein Structural Intelligence (Experimental PDB vs Computational AlphaFold)", h2))
            for p in pdb[:3]:
                story.append(
                    Paragraph(
                        f"• <b>[EXPERIMENTAL PDB] {_esc(p.get('pdb_id'))}</b> ({_esc(p.get('experimental_method'))}, "
                        f"Res: {_esc(p.get('resolution_angstrom') or 'N/A')} Å) — {_esc(p.get('title'))}",
                        small,
                    )
                )
            if af:
                story.append(
                    Paragraph(
                        f"• <b>[COMPUTATIONAL ALPHAFOLD PREDICTION — NOT EXPERIMENTAL] {_esc(af.get('entry_id'))}</b> "
                        f"(UniProt {_esc(af.get('uniprot_accession'))}, Global Confidence Metric: {_esc(af.get('global_metric_value'))})",
                        small,
                    )
                )

        # ---- 3. STANDARD RESEARCH QUESTIONNAIRE ----
        story.append(Paragraph("3. Standard Research Questionnaire (All Selected Questions)", h1))
        for q in predefined_qs:
            cites = ", ".join(f"{c.get('label', '')}" for c in q.get("citations", [])) or "No direct citation returned"
            story.append(Paragraph(f"[{_esc(q['question_id'])}] {_esc(q['question_text'])}", h2))
            q_tbl = Table(
                [
                    ["Assessment Status", f"{_esc(_human_label(q.get('execution_status')))}  |  {_esc(_human_label(q.get('confidence')))}"],
                    ["Detailed Finding", Paragraph(_esc(q.get("answer")), small)],
                    ["Supporting Evidence", Paragraph(_esc(" ".join(q.get("evidence") or []) or "Refer to the citations and domain tables below."), small)],
                    ["Source Citations", Paragraph(_esc(cites), small)],
                    ["Scope & Limitations", Paragraph(_esc(q.get("limitations") or "Standard source scope limitations apply."), small)],
                ],
                colWidths=[115, 395],
            )
            q_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
                        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(q_tbl)

        # ---- 4. USER-ADDED CUSTOM RESEARCH QUESTIONS ----
        story.append(Paragraph("4. User-Added Research Questions", h1))
        if not custom_qs:
            story.append(Paragraph("No custom questions were submitted for this research run.", body))
        else:
            for q in custom_qs:
                cites = ", ".join(c.get("label", "") for c in q.get("citations", [])) or "None"
                story.append(Paragraph(f"[{_esc(q['question_id'])}] {_esc(q['question_text'])}", h2))
                story.append(
                    Paragraph(
                        f"<b>Assigned Agents:</b> {_esc(', '.join(q.get('assigned_agents', [])))} | "
                        f"<b>Status:</b> {_esc(q.get('execution_status'))} | "
                        f"<b>Confidence:</b> {_esc(q.get('confidence'))}<br/>"
                        f"<b>Answer:</b> {_esc(q.get('answer'))}<br/>"
                        f"<b>Citations:</b> {_esc(cites)}<br/>"
                        f"<b>Limitations / Unanswered Aspects:</b> {_esc(q.get('limitations') or 'None noted')}",
                        small,
                    )
                )

        # ---- 5. CLINICAL TRIAL ANALYSIS (with Phase Chart) ----
        story.append(Paragraph("5. Clinical Trial Analysis", h1))
        ct_items = [e for e in evidence if e.get("module_id") == "clinical_trials"]
        if not ct_items:
            story.append(Paragraph("No clinical trial records were retrieved in the current scope.", small))
        else:
            phase_counts: dict[str, int] = {}
            ct_rows = [["NCT ID", "Phase & Status", "Sponsor", "Trial Title & Endpoints"]]
            for e in ct_items[:12]:
                m = e.get("metadata") or {}
                ph_list = m.get("phases") or ["N/A"]
                for ph in ph_list:
                    phase_counts[ph] = phase_counts.get(ph, 0) + 1
                ct_rows.append(
                    [
                        _esc(m.get("nct_id") or e.get("source_id")),
                        Paragraph(f"{_esc(', '.join(ph_list))}<br/>{_esc(m.get('status', 'N/A'))}", small),
                        Paragraph(_esc(m.get("sponsor", "N/A")), small),
                        Paragraph(_esc((e.get("claim") or "")[:200]), small),
                    ]
                )
            ct_tbl = Table(ct_rows, colWidths=[75, 95, 110, 230])
            ct_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(ct_tbl)
            chart = _build_bar_chart(
                "Retrieved Trial Distribution by Phase (Source: ClinicalTrials.gov API v2)",
                list(phase_counts.keys()),
                list(phase_counts.values()),
                "#0D9488",
            )
            if chart:
                story.append(Spacer(1, 6))
                story.append(chart)

        # ---- 6. SCIENTIFIC LITERATURE REVIEW ----
        story.append(Paragraph("6. Scientific Literature Review", h1))
        lit_items = [e for e in evidence if e.get("module_id") == "research"]
        self._append_evidence_table(story, lit_items, small, empty_msg="No scientific literature records were retrieved.")

        # ---- 7. SAFETY AND PHARMACOLOGY (with FAERS Chart & Disclaimer) ----
        story.append(Paragraph("7. Safety and Pharmacology", h1))
        fda = enrichment.get("openfda") or {}
        dm = enrichment.get("dailymed") or []
        lbl = fda.get("label") or {}
        faers = fda.get("adverse_events_summary") or []
        story.append(
            Paragraph(
                f"<b>OpenFDA Disclaimer:</b> {_esc(fda.get('disclaimer', 'FAERS reports are spontaneous and cannot establish causality or incidence.'))}",
                disclaimer_style,
            )
        )
        safety_rows = [
            ["Indications & Usage", Paragraph(_esc(lbl.get("indications_and_usage") or "Unavailable"), small)],
            ["Contraindications", Paragraph(_esc(lbl.get("contraindications") or "Unavailable"), small)],
            ["Boxed / Key Warnings", Paragraph(_esc(lbl.get("warnings") or "Unavailable"), small)],
            ["Adverse Reactions (Label)", Paragraph(_esc(lbl.get("adverse_reactions") or "Unavailable"), small)],
            ["Drug Interactions", Paragraph(_esc(lbl.get("drug_interactions") or "Unavailable"), small)],
            ["Clinical Pharmacology (PK/PD)", Paragraph(_esc(lbl.get("clinical_pharmacology") or "Unavailable"), small)],
            ["Specific Populations", Paragraph(_esc(lbl.get("use_in_specific_populations") or "Unavailable"), small)],
            ["DailyMed SPL Cross-Check", Paragraph(_esc(", ".join(f"{d.get('title')} ({d.get('published_date')})" for d in dm) or "None retrieved"), small)],
            ["FDA Recalls / Shortages", f"Recalls: {len(fda.get('recalls') or [])} | Shortages: {len(fda.get('shortages') or [])}"],
        ]
        s_tbl = Table(safety_rows, colWidths=[145, 365])
        s_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(s_tbl)
        if faers:
            f_chart = _build_bar_chart(
                "FAERS Top Reported Reactions (Source: OpenFDA FAERS | Spontaneous Non-Causal Counts)",
                [str(x.get("reaction", "")) for x in faers[:6]],
                [int(x.get("spontaneous_report_count", 0)) for x in faers[:6]],
                "#2563EB",
            )
            if f_chart:
                story.append(Spacer(1, 6))
                story.append(f_chart)

        # ---- 8-12 DOMAIN TABLES ----
        story.append(Paragraph("8. Formulation and Development Analysis", h1))
        form_items = [e for e in evidence if e.get("module_id") in ("research", "internal_knowledge")]
        self._append_evidence_table(story, form_items[:6], small, empty_msg="No formulation-specific evidence retrieved.")
        story.append(
            Paragraph(
                "<i>Note: Any formulation opportunities identified from literature or internal notes remain preliminary hypotheses requiring experimental ICH stability and bioequivalence validation.</i>",
                small,
            )
        )

        story.append(Paragraph("9. Patent Landscape", h1))
        self._append_evidence_table(
            story,
            [e for e in evidence if e.get("module_id") == "patents"],
            small,
            empty_msg="No patent records retrieved (configure EPO OPS credentials or check Europe PMC).",
        )

        story.append(Paragraph("10. Market Intelligence", h1))
        self._append_evidence_table(
            story,
            [e for e in evidence if e.get("module_id") == "market"],
            small,
            empty_msg="No public regulatory/market records retrieved; commercial IQVIA data requires licensed access.",
        )

        story.append(Paragraph("11. Supply Chain Analysis", h1))
        self._append_evidence_table(
            story,
            [e for e in evidence if e.get("module_id") == "supply_chain"],
            small,
            empty_msg="No supply chain / UN Comtrade / NDC records retrieved.",
        )

        story.append(Paragraph("12. Internal Document Findings", h1))
        self._append_evidence_table(
            story,
            [e for e in evidence if e.get("module_id") == "internal_knowledge"],
            small,
            empty_msg="No workspace PDF/TXT/DOCX passages matched this compound.",
        )

        # ---- 13. CROSS-SOURCE SYNTHESIS ----
        story.append(Paragraph("13. Cross-Source Synthesis", h1))
        if conflicts:
            for c in conflicts:
                story.append(Paragraph(f"• <b>Conflict — {_esc(c.get('topic'))}:</b> {_esc(c.get('description'))}", body))
        else:
            story.append(Paragraph("• No explicit cross-source contradictions were detected across retrieved records.", body))
        story.append(
            Paragraph(
                f"• Independent sources contributing evidence: {len({e.get('provider') for e in evidence})} provider(s).",
                body,
            )
        )

        # ---- 14. RESEARCH LIMITATIONS ----
        story.append(Paragraph("14. Research Limitations", h1))
        default_limits = [
            "Unavailable or unconfigured external APIs (e.g., licensed IQVIA commercial sales, EPO INPADOC legal-status fees, DGCIS India).",
            "Literature queries return abstracts/metadata unless open-access full text or user-uploaded PDFs are provided.",
            "Broad 6-digit UN Comtrade HS codes do not isolate individual molecules.",
        ]
        for g in (gaps or default_limits):
            story.append(Paragraph(f"• {_esc(g)}", small))

        # ---- 15. REFERENCES ----
        story.append(Paragraph("15. References", h1))
        if not evidence:
            story.append(Paragraph("No external or internal source records were retrieved.", small))
        else:
            ref_rows = [["#", "Source / Identifier", "Provider", "Published", "URL / Location"]]
            for idx, e in enumerate(evidence[:50], start=1):
                ref_rows.append(
                    [
                        str(idx),
                        Paragraph(_esc(e.get("source_id") or e.get("source_name")), small),
                        Paragraph(_esc(e.get("provider")), small),
                        _esc(e.get("published_at") or "N/A"),
                        Paragraph(_esc(e.get("source_url") or "Workspace Internal"), small),
                    ]
                )
            ref_tbl = Table(ref_rows, colWidths=[24, 120, 110, 68, 188])
            ref_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(ref_tbl)

        # ---- APPENDIX ----
        story.append(Paragraph("Appendix: Questionnaire Scope &amp; Agent Execution Status", h1))
        app_rows = [["Agent", "Module", "Status", "Records", "Duration (ms)", "Timestamp"]]
        for r in agent_runs:
            app_rows.append(
                [
                    _esc(r.get("agent_name")),
                    _esc(r.get("module_id")),
                    _esc(r.get("status")),
                    str(r.get("source_count", 0)),
                    str(r.get("duration_ms", 0)),
                    _esc(str(r.get("executed_at", ""))[:19]),
                ]
            )
        app_tbl = Table(app_rows, colWidths=[135, 80, 70, 50, 65, 110])
        app_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                ]
            )
        )
        story.append(app_tbl)

        doc.multiBuild(story)

    def _append_evidence_table(
        self, story: list[Any], items: list[dict[str, Any]], small_style: ParagraphStyle, empty_msg: str
    ) -> None:
        if not items:
            story.append(Paragraph(empty_msg, small_style))
            return
        tbl_rows = [["Source / ID", "Provider", "Published", "Finding / Claim"]]
        for e in items[:12]:
            tbl_rows.append(
                [
                    Paragraph(_esc(e.get("source_id") or e.get("source_name")), small_style),
                    Paragraph(_esc(e.get("provider")), small_style),
                    Paragraph(_esc(e.get("published_at") or "N/A"), small_style),
                    Paragraph(_esc((e.get("claim") or "")[:190]), small_style),
                ]
            )
        tbl = Table(tbl_rows, colWidths=[105, 95, 70, 240])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(tbl)
