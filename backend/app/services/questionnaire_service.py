"""API-driven Research Questionnaire Engine (Categories A-J + Custom Questions)."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from ..agents.base import AgentContext
from ..agents.master_agent import MasterAgent
from ..db import PharmaNexDB
from ..models import AgentResponse, AgentStatus, CompoundStructure, DataTrustLevel, EvidenceEnvelope, SourceScope, UserContext, utc_now_iso
from ..providers.hub import ProviderHub
from .compound_service import CompoundService
from .evidence_engine import EvidenceEngine


DEFAULT_CATEGORIES: list[dict[str, Any]] = [
    {
        "category_id": "A",
        "title": "Compound Identification and Molecular Properties",
        "primary_source": "PubChem PUG REST & RxNorm",
        "questions": [
            "What is the compound's full chemical name?",
            "What is its molecular formula?",
            "What is its molecular weight?",
            "What is its canonical SMILES?",
            "What is its InChI or InChIKey?",
            "What is its known mechanism of action?",
            "What are its major pharmacological properties?",
            "What molecular structure and conformer information are available?",
        ],
    },
    {
        "category_id": "B",
        "title": "Clinical Development and Trials",
        "primary_source": "ClinicalTrials.gov API v2",
        "questions": [
            "How many relevant clinical trials are registered?",
            "What are their respective development phases?",
            "What is the current recruitment status of each trial?",
            "What conditions are being investigated?",
            "What are the primary and secondary outcome measures?",
            "Which organisations or sponsors are conducting these trials?",
            "What trial results are available?",
            "Are there completed trials with published results?",
            "What important limitations or gaps exist in the available clinical evidence?",
        ],
    },
    {
        "category_id": "C",
        "title": "Scientific Literature",
        "primary_source": "PubMed, Europe PMC, Crossref & OpenAlex",
        "questions": [
            "What are the most relevant published studies on the compound?",
            "What therapeutic applications have been investigated?",
            "What efficacy findings have been reported?",
            "What adverse effects have been documented?",
            "What formulation research has been conducted?",
            "What are the major developments in recent literature?",
            "Are there contradictory findings across publications?",
            "What unanswered research questions remain?",
        ],
    },
    {
        "category_id": "D",
        "title": "Safety and Pharmacology",
        "primary_source": "OpenFDA, DailyMed, ChEMBL & Open Targets",
        "questions": [
            "What adverse effects are documented?",
            "What contraindications are reported?",
            "What important drug interactions are documented?",
            "What toxicity-related information is available?",
            "What pharmacokinetic characteristics are known?",
            "What pharmacodynamic characteristics are known?",
            "What populations require additional safety consideration?",
            "What evidence limitations exist in the available safety data?",
        ],
    },
    {
        "category_id": "E",
        "title": "Formulation and Development Opportunities",
        "primary_source": "PubMed & Internal Documents",
        "questions": [
            "What formulations are currently documented?",
            "What immediate-release and extended-release formulations exist?",
            "What formulation challenges have been reported?",
            "What stability issues have been investigated?",
            "What drug-delivery improvements have been proposed?",
            "What formulation innovations appear in scientific literature?",
            "What potential research opportunities can be identified?",
            "What additional experiments or evidence would be necessary to validate those opportunities?",
        ],
    },
    {
        "category_id": "F",
        "title": "Patent Intelligence",
        "primary_source": "EPO OPS & Europe PMC Patents",
        "questions": [
            "What relevant patents have been identified?",
            "Who are the applicants or patent owners?",
            "What are the relevant filing and publication dates?",
            "What patent families are associated with the compound?",
            "What formulation-related patents exist?",
            "What manufacturing or delivery technologies are covered?",
            "What legal-status information is available?",
            "What patent research gaps remain?",
        ],
    },
    {
        "category_id": "G",
        "title": "Market Intelligence",
        "primary_source": "OpenFDA Drugs@FDA (IQVIA if licensed)",
        "questions": [
            "What market information is available for the compound?",
            "What companies or manufacturers are identified?",
            "What market trends are supported by accessible sources?",
            "What competitive products or formulations are identified?",
            "What pricing information is available?",
            "What geographical market information is available?",
            "What data limitations exist?",
        ],
    },
    {
        "category_id": "H",
        "title": "Supply Chain and Trade Intelligence",
        "primary_source": "UN Comtrade & OpenFDA NDC",
        "questions": [
            "What import/export information is available?",
            "Which countries are identified as major trading partners?",
            "What trade values are reported?",
            "What reporting periods are covered?",
            "What quantities are available?",
            "What supply-chain patterns can be inferred?",
            "What limitations exist in mapping the compound to trade classifications?",
        ],
    },
    {
        "category_id": "I",
        "title": "Internal Documents",
        "primary_source": "Uploaded PDFs/TXT/DOCX & Internal Notes",
        "questions": [
            "What do the internal documents say about the compound?",
            "What formulation opportunities are mentioned?",
            "What concerns or risks have been identified?",
            "What research gaps are discussed?",
            "What conclusions are supported by internal records?",
            "Do internal documents contradict external research?",
            "Which documents and pages support the findings?",
        ],
    },
    {
        "category_id": "J",
        "title": "Integrated Research Assessment",
        "primary_source": "Cross-Agent MasterAgent Synthesis",
        "questions": [
            "What are the most important findings across all research sources?",
            "Which findings are supported by multiple independent sources?",
            "Where do sources disagree?",
            "What significant evidence gaps remain?",
            "What research opportunities deserve further investigation?",
            "Which conclusions have strong evidence and which remain preliminary?",
            "What additional data would improve the assessment?",
        ],
    },
]


def classify_custom_question(question_text: str, category: str = "J") -> list[str]:
    low = question_text.lower()
    agents: list[str] = []
    if any(w in low for w in ("trial", "clinical", "phase", "nct", "patient", "adherence")):
        agents.append("clinical_trials")
    if any(w in low for w in ("literature", "study", "paper", "efficacy", "formulation", "release", "side effect", "gi", "paediatric", "pcos")):
        agents.append("research")
    if any(w in low for w in ("patent", "ip", "fto", "claim", "controlled-release")):
        agents.append("patents")
    if any(w in low for w in ("market", "pricing", "manufacturer", "brand", "approval")):
        agents.append("market")
    if any(w in low for w in ("supply", "trade", "import", "export", "ndc", "hs code")):
        agents.append("supply_chain")
    if any(w in low for w in ("internal", "pdf", "document", "report", "formulation")):
        agents.append("internal_knowledge")
    if not agents:
        agents = ["research", "clinical_trials", "internal_knowledge"]
    return agents


def _format_claims_prose(records: list[EvidenceEnvelope], limit: int = 3) -> str:
    """Format retrieved evidence claims into clean, formal human-readable prose."""
    items = records[:limit]
    if not items:
        return ""
    sentences: list[str] = []
    for idx, r in enumerate(items):
        src = (
            f"{r.document_location.filename}, page {r.document_location.page_number}"
            if r.document_location
            else (r.source_id or r.source_name)
        )
        claim = r.claim.strip().rstrip(".")
        if idx == 0:
            sentences.append(f"According to {src}, {claim[0].lower() + claim[1:] if len(claim) > 1 else claim}.")
        else:
            sentences.append(f"Additionally, {src} reports that {claim[0].lower() + claim[1:] if len(claim) > 1 else claim}.")
    return " ".join(sentences)


class QuestionnaireService:
    """Manages structured pharmaceutical research questionnaires and cross-API execution."""

    def __init__(
        self,
        db: PharmaNexDB,
        master_agent: MasterAgent,
        compound_service: CompoundService,
        provider_hub: ProviderHub,
    ) -> None:
        self.db = db
        self.master_agent = master_agent
        self.compound_service = compound_service
        self.provider_hub = provider_hub
        self.evidence_engine = EvidenceEngine()
        self._init_table()

    def _init_table(self) -> None:
        with self.db.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS research_runs (
                    research_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    compound_id TEXT,
                    compound_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    questions_json TEXT NOT NULL,
                    bundle_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def get_default_questionnaire(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for cat in DEFAULT_CATEGORIES:
            questions = []
            for idx, q in enumerate(cat["questions"], start=1):
                questions.append(
                    {
                        "question_id": f"{cat['category_id']}{idx}",
                        "question_text": q,
                        "category": cat["category_id"],
                        "category_title": cat["title"],
                        "question_type": "predefined",
                    }
                )
            out.append(
                {
                    "category_id": cat["category_id"],
                    "title": cat["title"],
                    "primary_source": cat["primary_source"],
                    "questions": questions,
                }
            )
        return out

    def create_research_run(
        self,
        user: UserContext,
        compound_id: str | None,
        compound_name: str,
        selected_question_ids: list[str],
        custom_questions: list[dict[str, str]],
        document_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        research_id = f"res-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        questions: list[dict[str, Any]] = []

        selected_set = set(selected_question_ids)
        for cat in DEFAULT_CATEGORIES:
            for idx, q_text in enumerate(cat["questions"], start=1):
                qid = f"{cat['category_id']}{idx}"
                if not selected_set or qid in selected_set:
                    questions.append(
                        {
                            "question_id": qid,
                            "question_text": q_text,
                            "category": cat["category_id"],
                            "category_title": cat["title"],
                            "question_type": "predefined",
                            "assigned_agents": self._agents_for_category(cat["category_id"]),
                            "execution_status": "pending",
                            "answer": "",
                            "evidence": [],
                            "citations": [],
                            "confidence": "pending",
                            "limitations": "",
                        }
                    )

        for idx, cq in enumerate(custom_questions, start=1):
            q_text = (cq.get("question_text") or "").strip()
            if not q_text:
                continue
            cat_id = cq.get("category") or "J"
            cat_title = next((c["title"] for c in DEFAULT_CATEGORIES if c["category_id"] == cat_id), "Custom Research Question")
            questions.append(
                {
                    "question_id": f"CUSTOM-{idx}",
                    "question_text": q_text,
                    "category": cat_id,
                    "category_title": cat_title,
                    "question_type": "user_added",
                    "assigned_agents": classify_custom_question(q_text, cat_id),
                    "execution_status": "pending",
                    "answer": "",
                    "evidence": [],
                    "citations": [],
                    "confidence": "pending",
                    "limitations": "",
                }
            )

        bundle = {"document_ids": document_ids or []}
        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO research_runs(
                    research_id, workspace_id, owner_id, compound_id, compound_name,
                    status, questions_json, bundle_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    research_id,
                    user.workspace_id,
                    user.user_id,
                    compound_id,
                    compound_name,
                    json.dumps(questions),
                    json.dumps(bundle),
                    now,
                    now,
                ),
            )

        return {
            "research_id": research_id,
            "compound_id": compound_id,
            "compound_name": compound_name,
            "status": "pending",
            "questions": questions,
            "created_at": now,
        }

    def get_research_run(self, research_id: str, user: UserContext) -> dict[str, Any] | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE research_id = ? AND workspace_id = ? AND owner_id = ?",
                (research_id, user.workspace_id, user.user_id),
            ).fetchone()
            if not row:
                return None
            return {
                "research_id": row["research_id"],
                "compound_id": row["compound_id"],
                "compound_name": row["compound_name"],
                "status": row["status"],
                "questions": json.loads(row["questions_json"]),
                "bundle": json.loads(row["bundle_json"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }

    async def execute_research_run(self, research_id: str, user: UserContext) -> dict[str, Any]:
        run = self.get_research_run(research_id, user)
        if not run:
            raise KeyError("Research run not found.")

        compound_name = run["compound_name"]
        compound_id = run["compound_id"]
        questions = run["questions"]
        doc_ids = run["bundle"].get("document_ids", [])

        self._update_status(research_id, user, "running", questions, run["bundle"])

        # 1. Resolve compound structure & shared provider enrichment concurrently
        struct_task = asyncio.create_task(
            self.compound_service.get_structure(compound_id)
            if compound_id
            else self._resolve_structure_by_name(compound_name)
        )
        enrich_task = asyncio.create_task(self.provider_hub.enrich_compound_profile(compound_name))

        # 2. Run all 6 specialist agents concurrently
        agent_tasks = {}
        for mod_id, agent in self.master_agent.agents.items():
            ctx = AgentContext(
                request_id=research_id,
                workspace_id=user.workspace_id,
                owner_id=user.user_id,
                query=compound_name,
                compound_id=compound_id,
                compound_name=compound_name,
                document_ids=doc_ids,
                source_scope=SourceScope.ALL_SOURCES,
                timeout_seconds=self.master_agent.settings.agent_timeout_seconds,
                enable_live_external=self.master_agent.settings.enable_live_external,
            )
            agent_tasks[mod_id] = asyncio.create_task(agent.execute_with_resilience(ctx))

        struct_res, enrich_res = await asyncio.gather(struct_task, enrich_task)
        agent_responses: dict[str, AgentResponse] = {}
        for mod_id, t in agent_tasks.items():
            agent_responses[mod_id] = await t

        merged = self.evidence_engine.merge(list(agent_responses.values()))

        # 3. Answer every selected predefined + custom question deterministically from retrieved evidence
        answered_questions = [
            self._answer_question(
                q=q,
                compound_name=compound_name,
                structure=struct_res,
                enrichment=enrich_res,
                agent_responses=agent_responses,
                merged_records=merged.records,
                conflicts=[c.model_dump() for c in merged.conflicts],
                gaps=merged.gaps,
            )
            for q in questions
        ]

        bundle = {
            "document_ids": doc_ids,
            "structure": struct_res.model_dump() if struct_res else None,
            "enrichment": enrich_res,
            "agent_runs": [
                {
                    "agent_name": r.agent_name,
                    "module_id": r.module_id,
                    "status": r.status.value,
                    "duration_ms": r.duration_ms,
                    "source_count": len(r.evidence_snippets),
                    "error": r.error_details,
                    "executed_at": r.executed_at,
                }
                for r in agent_responses.values()
            ],
            "evidence": [e.model_dump() for e in merged.records],
            "conflicts": [c.model_dump() for c in merged.conflicts],
            "gaps": merged.gaps,
        }

        self._update_status(research_id, user, "completed", answered_questions, bundle)
        return self.get_research_run(research_id, user)  # type: ignore[return-value]

    async def _resolve_structure_by_name(self, name: str) -> CompoundStructure | None:
        res = await self.compound_service.search(name)
        if res.results:
            return await self.compound_service.get_structure(res.results[0].compound_id)
        return None

    def _update_status(
        self,
        research_id: str,
        user: UserContext,
        status: str,
        questions: list[dict[str, Any]],
        bundle: dict[str, Any],
    ) -> None:
        with self.db.connection() as conn:
            conn.execute(
                """
                UPDATE research_runs
                SET status = ?, questions_json = ?, bundle_json = ?, updated_at = ?
                WHERE research_id = ? AND workspace_id = ? AND owner_id = ?
                """,
                (status, json.dumps(questions), json.dumps(bundle), utc_now_iso(), research_id, user.workspace_id, user.user_id),
            )

    def _agents_for_category(self, cat: str) -> list[str]:
        mapping = {
            "A": ["pubchem", "rxnorm", "chembl"],
            "B": ["clinical_trials"],
            "C": ["research"],
            "D": ["openfda", "dailymed", "chembl", "opentargets"],
            "E": ["research", "internal_knowledge"],
            "F": ["patents"],
            "G": ["market"],
            "H": ["supply_chain"],
            "I": ["internal_knowledge"],
            "J": ["clinical_trials", "research", "patents", "market", "supply_chain", "internal_knowledge"],
        }
        return mapping.get(cat, ["research"])

    def _answer_question(
        self,
        q: dict[str, Any],
        compound_name: str,
        structure: CompoundStructure | None,
        enrichment: dict[str, Any],
        agent_responses: dict[str, AgentResponse],
        merged_records: list[EvidenceEnvelope],
        conflicts: list[dict[str, Any]],
        gaps: list[str],
    ) -> dict[str, Any]:
        cat = q["category"]
        q_text = q["question_text"]
        low = q_text.lower()

        rx = enrichment.get("rxnorm") or {}
        chembl = enrichment.get("chembl") or {}
        ot = enrichment.get("opentargets") or {}
        fda = enrichment.get("openfda") or {}
        dm = enrichment.get("dailymed") or []
        pdb = enrichment.get("rcsb_pdb") or []
        af = enrichment.get("alphafold") or {}

        citations: list[dict[str, Any]] = []
        ev_texts: list[str] = []
        answer = ""
        status = "answered"
        confidence = "high"
        limitations = ""

        # Category A: Compound Identification & Molecular Properties
        if cat == "A" and q["question_type"] == "predefined":
            if not structure and not rx and not chembl:
                status = "insufficient_evidence"
                confidence = "low"
                answer = f"Compound identification for '{compound_name}' could not be retrieved from PubChem/RxNorm."
                limitations = "PubChem PUG REST or RxNorm returned no matching compound record."
            else:
                if "full chemical name" in low:
                    answer = f"{structure.canonical_name if structure else rx.get('name', compound_name)} (RxCUI: {rx.get('rxcui', 'N/A')}, ChEMBL: {chembl.get('chembl_id', 'N/A')})."
                elif "formula" in low:
                    answer = f"Molecular formula: {structure.formula if structure else 'Unavailable'}."
                elif "molecular weight" in low:
                    mw = structure.molecular_weight if structure else None
                    answer = f"Molecular weight: {mw} g/mol." if mw else "Molecular weight unavailable in retrieved record."
                elif "smiles" in low:
                    answer = f"Canonical SMILES: {structure.smiles}" if (structure and structure.smiles) else "Canonical SMILES unavailable."
                elif "inchi" in low:
                    answer = f"InChIKey: {structure.inchi_key}" if (structure and structure.inchi_key) else "InChIKey unavailable."
                elif "mechanism" in low:
                    mechs = [m.get("mechanism_of_action") for m in (chembl.get("mechanisms") or []) if m.get("mechanism_of_action")]
                    ot_mechs = [t.get("mechanism") for t in (ot.get("targets") or []) if t.get("mechanism")]
                    combined_mechs = list(dict.fromkeys(mechs + ot_mechs))
                    if combined_mechs:
                        answer = f"Documented mechanisms (ChEMBL/Open Targets): {'; '.join(combined_mechs)}."
                    else:
                        status = "insufficient_evidence"
                        confidence = "low"
                        answer = "Mechanism of action records were not returned by ChEMBL/Open Targets for this query."
                elif "pharmacological" in low:
                    classes = rx.get("drug_classes") or []
                    max_phase = chembl.get("max_phase")
                    acts = chembl.get("activities") or []
                    parts = []
                    if classes:
                        parts.append(f"RxClass classifications: {', '.join(classes[:4])}")
                    if max_phase is not None:
                        parts.append(f"ChEMBL max clinical phase: {max_phase}")
                    if acts:
                        a0 = acts[0]
                        parts.append(f"Sample bioactivity: {a0.get('standard_type')} = {a0.get('standard_value')} {a0.get('standard_units') or ''} ({a0.get('target_pref_name')})")
                    if parts:
                        answer = ". ".join(parts) + "."
                    else:
                        status = "partially_answered"
                        confidence = "medium"
                        answer = f"Basic identity resolved for {compound_name}; detailed ChEMBL/RxClass pharmacological records were limited."
                else:
                    if structure and structure.conformer_available:
                        answer = f"3D conformer available ({len(structure.atoms)} atoms, {len(structure.bonds)} bonds; source: {structure.structure_source}). Experimental PDB complexes found: {len(pdb)}. AlphaFold prediction: {'Available' if af else 'Not retrieved'}."
                    else:
                        status = "partially_answered"
                        answer = "3D conformer coordinates are currently unavailable from PubChem; no synthetic coordinates were generated."

                if structure and structure.pubchem_cid:
                    citations.append({"label": f"PubChem CID:{structure.pubchem_cid}", "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{structure.pubchem_cid}", "provider": "PubChem"})
                if rx.get("rxcui"):
                    citations.append({"label": f"RxNorm RxCUI:{rx['rxcui']}", "url": rx.get("url"), "provider": "NLM RxNorm"})
                if chembl.get("chembl_id"):
                    citations.append({"label": f"ChEMBL:{chembl['chembl_id']}", "url": chembl.get("url"), "provider": "ChEMBL"})
                limitations = "In-vitro bioactivity measurements and AlphaFold predictions do not alone prove clinical efficacy or experimental structure."

        # Category D: Safety & Pharmacology (OpenFDA + DailyMed + ChEMBL)
        elif cat == "D" and q["question_type"] == "predefined":
            lbl = fda.get("label") or {}
            faers = fda.get("adverse_events_summary") or []
            recalls = fda.get("recalls") or []
            if "adverse" in low:
                if lbl.get("adverse_reactions") or faers:
                    faers_str = ", ".join(f"{f['reaction']} ({f['spontaneous_report_count']} reports)" for f in faers[:4])
                    answer = f"FDA Label Adverse Reactions: {lbl.get('adverse_reactions', 'See label')[:260]}. Top FAERS spontaneous reactions: {faers_str or 'None retrieved'}."
                else:
                    status = "insufficient_evidence"
                    answer = "No FDA label or FAERS adverse-event records were retrieved for this compound."
            elif "contraindication" in low:
                answer = lbl.get("contraindications") or "Contraindications section was not returned in OpenFDA label."
                if not lbl.get("contraindications"):
                    status = "insufficient_evidence"
            elif "interaction" in low:
                answer = lbl.get("drug_interactions") or "Drug interactions section was not returned in OpenFDA label."
                if not lbl.get("drug_interactions"):
                    status = "insufficient_evidence"
            elif "pharmacokinetic" in low or "pharmacodynamic" in low:
                answer = lbl.get("clinical_pharmacology") or "Clinical pharmacology section unavailable from OpenFDA label."
                if not lbl.get("clinical_pharmacology"):
                    status = "insufficient_evidence"
            elif "population" in low:
                answer = lbl.get("use_in_specific_populations") or "Specific-populations labeling section unavailable from OpenFDA."
                if not lbl.get("use_in_specific_populations"):
                    status = "insufficient_evidence"
            elif "toxicity" in low:
                answer = lbl.get("warnings") or f"Recalls found: {len(recalls)}. Detailed non-clinical toxicology requires full regulatory dossier."
                if not lbl.get("warnings"):
                    status = "partially_answered"
            else:
                answer = f"Safety evidence relies on OpenFDA labels/FAERS and DailyMed SPLs ({len(dm)} SPL records). {fda.get('disclaimer', '')}"

            if lbl.get("url"):
                citations.append({"label": f"OpenFDA Label ({lbl.get('set_id', 'SPL')})", "url": lbl.get("url"), "provider": "OpenFDA"})
            for d_item in dm[:2]:
                citations.append({"label": f"DailyMed SPL ({d_item['setid'][:10]})", "url": d_item.get("url"), "provider": "DailyMed"})
            limitations = fda.get("disclaimer") or "FAERS counts are spontaneous reports and do not establish causality or incidence."
            if status == "insufficient_evidence":
                confidence = "low"

        # Category B: Clinical Development and Trials (tailored per question)
        elif cat == "B" and q["question_type"] == "predefined":
            ct_recs = [r for r in merged_records if r.module_id == "clinical_trials"]
            if not ct_recs:
                ct_resp = agent_responses.get("clinical_trials")
                status = "unavailable" if ct_resp and ct_resp.status != AgentStatus.COMPLETED else "insufficient_evidence"
                confidence = "low"
                answer = (
                    f"Clinical trial evidence could not be retrieved from ClinicalTrials.gov API v2 for {compound_name}. "
                    f"({ct_resp.error_details if ct_resp and ct_resp.error_details else 'No matching studies returned.'})"
                )
                limitations = "Registry unavailability or empty query scope does not imply absence of clinical studies."
            else:
                metas = [r.metadata for r in ct_recs]
                if "how many" in low:
                    answer = f"Retrieved {len(ct_recs)} deduplicated clinical trial record(s) from ClinicalTrials.gov API v2 for {compound_name} (top-ranked query sample; full registry contains additional historical studies)."
                elif "phase" in low:
                    phases = sorted({p for m in metas for p in (m.get("phases") or ["N/A"])})
                    answer = f"Observed development phases across retrieved studies: {', '.join(phases)}."
                elif "recruitment status" in low or "current" in low:
                    counts: dict[str, int] = {}
                    for m in metas:
                        st = m.get("status", "UNKNOWN")
                        counts[st] = counts.get(st, 0) + 1
                    answer = "Recruitment status breakdown of retrieved trials: " + ", ".join(f"{k}: {v}" for k, v in counts.items()) + "."
                elif "condition" in low:
                    conds = sorted({c for m in metas for c in (m.get("conditions") or [])})
                    answer = f"Investigated conditions include: {', '.join(conds[:8]) or 'Not specified in summaries'}."
                elif "outcome" in low:
                    eps = [ep for m in metas for ep in (m.get("primary_endpoints") or []) if ep]
                    answer = f"Primary outcome measures reported: {'; '.join(eps[:5]) or 'Outcome details require opening individual NCT protocol records'}."
                elif "sponsor" in low or "organisation" in low:
                    sponsors = sorted({m.get("sponsor", "Unspecified") for m in metas})
                    answer = f"Lead sponsors/organisations across retrieved trials: {', '.join(sponsors[:6])}."
                elif "published results" in low or "trial results" in low:
                    completed = [m.get("nct_id") for m in metas if str(m.get("status", "")).upper() == "COMPLETED"]
                    answer = (
                        f"Completed studies in retrieved sample: {', '.join(completed) if completed else 'None in top sample'}. "
                        "Note: registry 'COMPLETED' status is distinct from posted peer-reviewed or ClinicalTrials results tables; inspect individual NCT URLs for posted results modules."
                    )
                    status = "partially_answered"
                else:
                    answer = "Key clinical evidence limitations: only top-ranked ClinicalTrials.gov API v2 records are sampled here; full eligibility criteria, full statistical results, and non-US registries (e.g., CTRI/EUCTR) require dedicated inspection."
                ev_texts = [r.excerpt[:220] for r in ct_recs[:3]]
                citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in ct_recs[:5]]
                limitations = ct_recs[0].limitations

        # Category C: Scientific Literature (tailored per question)
        elif cat == "C" and q["question_type"] == "predefined":
            lit_recs = [r for r in merged_records if r.module_id == "research"]
            if not lit_recs:
                lit_resp = agent_responses.get("research")
                status = "unavailable" if lit_resp and lit_resp.status != AgentStatus.COMPLETED else "insufficient_evidence"
                confidence = "low"
                answer = f"Scientific literature could not be retrieved for {compound_name} ({lit_resp.error_details if lit_resp else 'No matching records'})."
                limitations = "Abstract-only or unavailable literature API does not imply absence of published studies."
            else:
                if "most relevant" in low or "major developments" in low:
                    answer = "Key retrieved publications: " + "; ".join(f"{r.claim}" for r in lit_recs[:4])
                elif "contradictory" in low:
                    if conflicts:
                        answer = "Identified literature/cross-source divergences: " + "; ".join(c["description"] for c in conflicts)
                    else:
                        answer = "No explicit contradictions were detected among the retrieved abstracts/metadata; full-text systematic screening is required to rule out conflicting subgroup findings."
                        status = "partially_answered"
                elif "unanswered" in low:
                    answer = "Remaining unanswered questions require full-text review of primary papers, long-term comparative effectiveness data, and unpublished negative trials (only metadata/abstracts were retrieved)."
                    status = "partially_answered"
                else:
                    answer = "Evidence from retrieved literature metadata and abstracts indicates the following: " + _format_claims_prose(lit_recs, 3)
                ev_texts = [r.excerpt[:220] for r in lit_recs[:3]]
                citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in lit_recs[:5]]
                limitations = "Only publication metadata and available abstracts were retrieved; full text was not read unless open-access/uploaded."

        # Category E: Formulation & Development Opportunities
        elif cat == "E" and q["question_type"] == "predefined":
            form_recs = [r for r in merged_records if r.module_id in ("research", "internal_knowledge", "supply_chain")]
            if not form_recs:
                status = "insufficient_evidence"
                confidence = "low"
                answer = f"Insufficient formulation-specific records retrieved for {compound_name} from accessible literature or uploaded documents."
                limitations = "Upload internal formulation reports or enable live literature APIs for deeper formulation analysis."
            else:
                if "opportunit" in low or "validate" in low or "innovation" in low:
                    answer = (
                        "Preliminary Research Opportunity (Unvalidated): "
                        + _format_claims_prose(form_recs, 2)
                        + " Validating this opportunity requires formal ICH Q1A stability studies, dissolution profiling, bioequivalence/PK bridging, and toxicology review."
                    )
                    status = "partially_answered"
                    confidence = "medium"
                else:
                    answer = "Documented formulation evidence shows: " + _format_claims_prose(form_recs, 3)
                ev_texts = [r.excerpt[:220] for r in form_recs[:3]]
                citations = [
                    {
                        "label": f"{r.document_location.filename} (p. {r.document_location.page_number})" if r.document_location else (r.source_id or r.source_name),
                        "url": r.source_url,
                        "provider": r.provider,
                    }
                    for r in form_recs[:4]
                ]
                limitations = "Potential formulation opportunities are hypotheses only, not proven therapeutic improvements."

        # Category F: Patent Intelligence
        elif cat == "F" and q["question_type"] == "predefined":
            pat_recs = [r for r in merged_records if r.module_id == "patents"]
            if not pat_recs:
                pat_resp = agent_responses.get("patents")
                status = "unavailable" if pat_resp and pat_resp.status != AgentStatus.COMPLETED else "insufficient_evidence"
                confidence = "low"
                answer = f"Patent records could not be retrieved ({pat_resp.error_details if pat_resp else 'No records returned'}). Verify EPO OPS credentials or patent office search."
                limitations = "Incomplete bibliographic search cannot establish freedom-to-operate (FTO) or patent expiry."
            else:
                if "legal-status" in low or "gaps" in low:
                    answer = (
                        f"Retrieved {len(pat_recs)} patent publication record(s). Legal status: publication records only; "
                        "grant status, fee-maintenance, supplementary protection certificates (SPCs), and expiry require EPO INPADOC legal-status verification."
                    )
                    status = "partially_answered"
                    confidence = "medium"
                else:
                    answer = "Identified patent publications include: " + _format_claims_prose(pat_recs, 3)
                ev_texts = [r.excerpt[:220] for r in pat_recs[:3]]
                citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in pat_recs[:4]]
                limitations = pat_recs[0].limitations

        # Category G: Market Intelligence
        elif cat == "G" and q["question_type"] == "predefined":
            mkt_recs = [r for r in merged_records if r.module_id == "market"]
            if "pricing" in low or "market size" in low or "revenue" in low:
                status = "insufficient_evidence"
                confidence = "low"
                answer = (
                    f"Commercial pricing, dollar market size, and IQVIA sales volume for {compound_name} are not available because licensed commercial market feeds (e.g. IQVIA) are not configured. "
                    + (f"Permitted public regulatory context (OpenFDA Drugs@FDA): {mkt_recs[0].claim}" if mkt_recs else "")
                )
                limitations = "Never fabricate market size, revenue, or pricing without licensed commercial datasets."
                if mkt_recs:
                    citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in mkt_recs[:3]]
            elif not mkt_recs:
                mkt_resp = agent_responses.get("market")
                status = "unavailable" if mkt_resp and mkt_resp.status != AgentStatus.COMPLETED else "insufficient_evidence"
                confidence = "low"
                answer = f"No permitted public market/approval records were retrieved for {compound_name}."
                limitations = "Licensed IQVIA dataset unavailable; public regulatory records returned no matches."
            else:
                answer = "Based on permitted public regulatory records from OpenFDA Drugs@FDA: " + _format_claims_prose(mkt_recs, 4)
                ev_texts = [r.excerpt[:220] for r in mkt_recs[:3]]
                citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in mkt_recs[:4]]
                status = "partially_answered"
                confidence = "medium"
                limitations = mkt_recs[0].limitations

        # Category H: Supply Chain & Trade Intelligence
        elif cat == "H" and q["question_type"] == "predefined":
            sc_recs = [r for r in merged_records if r.module_id == "supply_chain"]
            if not sc_recs:
                sc_resp = agent_responses.get("supply_chain")
                status = "unavailable" if sc_resp and sc_resp.status != AgentStatus.COMPLETED else "insufficient_evidence"
                confidence = "low"
                answer = f"Supply chain and trade records were unavailable for {compound_name}."
                limitations = "Broad HS commodity codes cannot isolate individual molecules without bill-of-lading data."
            else:
                hs_codes = sorted({r.metadata.get("hs_code") for r in sc_recs if r.metadata.get("hs_code")})
                uncertain = any(r.metadata.get("hs_uncertain") for r in sc_recs)
                if "limitation" in low or "mapping" in low:
                    answer = (
                        f"Mapped HS classification basket(s): {', '.join(hs_codes) or 'Unspecified'}. "
                        f"Classification uncertainty: {'HIGH (broad 6-digit HS basket groups multiple chemicals and is not molecule-exclusive)' if uncertain else 'Specific molecule code'}."
                    )
                else:
                    answer = "Supply chain and trade records from OpenFDA NDC and UN Comtrade indicate: " + _format_claims_prose(sc_recs, 4)
                ev_texts = [r.excerpt[:220] for r in sc_recs[:3]]
                citations = [{"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider} for r in sc_recs[:4]]
                status = "partially_answered" if uncertain else "answered"
                confidence = "medium"
                limitations = "Broad HS commodity codes do not isolate single-molecule customs volumes; Indian DGCIS lacks a public JSON API."

        # Category I: Internal Documents
        elif cat == "I" and q["question_type"] == "predefined":
            doc_recs = [r for r in merged_records if r.module_id == "internal_knowledge"]
            if not doc_recs:
                status = "insufficient_evidence"
                confidence = "low"
                answer = f"No internal notes or uploaded PDF/TXT/DOCX passages matched '{compound_name}' in the current workspace."
                limitations = "Upload relevant PDF, TXT, or DOCX reports to populate internal document intelligence."
            else:
                answer = "Findings from workspace and internal documents indicate: " + _format_claims_prose(doc_recs, 4)
                ev_texts = [r.excerpt[:240] for r in doc_recs[:4]]
                citations = [
                    {
                        "label": f"{r.document_location.filename} (p. {r.document_location.page_number})" if r.document_location else r.source_name,
                        "url": None,
                        "provider": r.provider,
                    }
                    for r in doc_recs[:5]
                ]
                confidence = "high" if any(r.data_status == DataTrustLevel.UPLOADED for r in doc_recs) else "medium"
                limitations = "Internal notes and uploaded drafts are user-provided evidence and are not peer-reviewed clinical proof."

        # Category J: Integrated Research Assessment
        elif cat == "J" and q["question_type"] == "predefined":
            live_cnt = sum(1 for r in merged_records if r.data_status in (DataTrustLevel.LIVE, DataTrustLevel.CACHED))
            up_cnt = sum(1 for r in merged_records if r.data_status == DataTrustLevel.UPLOADED)
            answer = (
                f"Cross-agent synthesis for {compound_name} gathered {len(merged_records)} normalized evidence records "
                f"({live_cnt} live external, {up_cnt} uploaded document passages). "
                f"Detected {len(conflicts)} cross-source conflict(s) and {len(gaps)} coverage gap(s)."
            )
            if "disagree" in low and conflicts:
                answer += " Key divergence: " + "; ".join(c["description"] for c in conflicts[:2])
            if "gap" in low or "additional data" in low:
                answer += " Gaps: " + ("; ".join(gaps[:2]) if gaps else "Full-text screening and licensed commercial/customs feeds.")
            citations = [
                {"label": r.source_id or r.source_name, "url": r.source_url, "provider": r.provider}
                for r in merged_records[:5]
            ]
            confidence = "medium"
            limitations = "Integrated assessment reflects only the sources accessible during this run."

        # Custom User-Added Questions (dynamically routed across relevant agents)
        else:
            target_mods = q.get("assigned_agents") or self._agents_for_category(cat)
            rel_records = [r for r in merged_records if r.module_id in target_mods]
            if not rel_records:
                failed_mods = [
                    f"{m} ({agent_responses[m].status.value}: {agent_responses[m].error_details})"
                    for m in target_mods
                    if m in agent_responses and agent_responses[m].status != AgentStatus.COMPLETED
                ]
                status = "unavailable" if failed_mods else "insufficient_evidence"
                confidence = "low"
                answer = (
                    f"This custom question could not be answered with the currently accessible sources for {compound_name}. "
                    + (f"Unavailable/failed modules: {'; '.join(failed_mods)}." if failed_mods else "No matching records were returned in the queried datasets.")
                )
                limitations = "Do not infer absence of real-world evidence from empty/unavailable API responses."
            else:
                snippets_used = rel_records[:4]
                answer = _format_claims_prose(snippets_used, 4)
                ev_texts = [r.excerpt[:240] for r in snippets_used]
                for r in snippets_used:
                    loc = r.document_location
                    label = f"{loc.filename} (p. {loc.page_number})" if loc else (r.source_id or r.source_name)
                    citations.append({"label": label, "url": r.source_url, "provider": r.provider})
                confidence = "high" if any(r.data_status in (DataTrustLevel.LIVE, DataTrustLevel.UPLOADED) for r in snippets_used) else "medium"
                limitations = snippets_used[0].limitations

        return {
            **q,
            "execution_status": status,
            "answer": answer,
            "evidence": ev_texts,
            "citations": citations,
            "confidence": confidence,
            "limitations": limitations,
        }
