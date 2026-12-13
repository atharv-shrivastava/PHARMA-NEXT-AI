# PharmaNex AI — Architecture, Physics & Operations Guide

## 1. System Overview & Module Map

### Frontend (`frontend/src/`)
| File | Responsibility |
| --- | --- |
| `types/molecule.ts` | `NavAtomNode`, `NavBondEdge`, `PhysicsConfig` (`DEFAULT_PHYSICS_CONFIG`), and the 9-node `PHARMANEX_NAV_NODES` topology (`Explorer`, `Trials`, `Literature`, `Patents`, `Market`, `Supply`, `Documents`, `Report PDF`, `API Status`). |
| `hooks/useMoleculePhysics.ts` | Pre-allocated zero-allocation spring-mass + covalent bond-coupling solver (`stepPhysics`), pointer proximity field (`setPointerWorld`), scroll velocity shear listener, and outward conformational ripple (`triggerPulse`). |
| `components/MoleculeNavCanvas.tsx` | React Three Fiber `<Canvas>` rendering `MeshPhysicalMaterial` atoms, dynamic covalent bond cylinders with stress/tension color feedback, orbital rings, and raycast pointer plane. |
| `components/MolecularNavBar.tsx` | Accessible primary `<nav aria-label="Primary">` wrapper with keyboard arrow/Tab/Enter navigation, element badges, hover subtitle, compound search, workspace switcher, Light/Dark theme toggle, and 2D SVG WebGL fallback. |
| `components/MolecularNavStage.tsx` | Central 3D compound viewer (PubChem SDF 3D conformers + click-to-inspect atom/bond HUD) surrounded by the 6 orbital domain beacons and synchronized with backend SSE lifecycle states (`IDLE` → `SUBMITTED` → `RETRIEVING` → `PROCESSING` → `STREAMING` → simultaneous `BURST_RESET`). |
| `components/ChatWorkspace.tsx` | Streaming research chat, multi-file upload (`PDF`, `TXT`, `DOCX`), scope selector (`Uploaded Documents`, `PharmaNex Research`, `All Sources`), clickable page citations, and inline report export. |
| `components/QuestionnairePanel.tsx` | 10-category predefined pharmaceutical questionnaire (A–J), custom question builder/editor, multi-agent execution view, and in-app PDF preview/download modal. |
| `components/ProviderStatusPanel.tsx` | Live connectivity monitor for all 13 external biomedical & regulatory APIs (`Run Live Metformin API Check`). |
| `theme.tsx` & `styles.css` | Centralized Light (`#f6f4ef` warm ivory) and Dark (`#060d18` deep navy) design tokens synced to `[data-theme]` + `localStorage` (`pharmanex_theme`). |

### Backend (`backend/app/`)
| File | Responsibility |
| --- | --- |
| `main.py` | FastAPI modular monolith mounting all REST/SSE endpoints and static `frontend/dist`. |
| `agents/master_agent.py` | Request planner, bounded concurrent specialist coordinator, conversational greeting handler, and SSE event emitter. |
| `agents/clinical_trials.py` | ClinicalTrials.gov REST API v2 adapter. |
| `agents/pubmed.py` | NCBI PubMed E-utilities + Europe PMC + NIH RePORTER literature/funding enrichment with PMID/DOI deduplication. |
| `agents/patent.py` | EPO Open Patent Services (OAuth 2.0 when configured) + Europe PMC Patents fallback. |
| `agents/market.py` | OpenFDA Drugs@FDA approvals & marketing status (commercial IQVIA requires licensed credentials). |
| `agents/supply_chain.py` | OpenFDA NDC Directory + UN Comtrade HS flow preview with explicit HS-code uncertainty markers. |
| `agents/internal_knowledge.py` | Workspace-scoped PDF/TXT/DOCX RAG + internal baseline notes. |
| `providers/*.py` & `providers/hub.py` | 13 documented provider adapters (`openfda`, `dailymed`, `rxnorm`, `chembl`, `opentargets`, `uniprot`, `rcsb`, `alphafold`, `europepmc`, `crossref`, `openalex`, `nih_reporter`, `cdsco`) with TTL cache, throttling, backoff retries, and health tracking. |
| `services/compound_service.py` | Curated validated 3D conformers + PubChem PUG-REST V2000 SDF parser (`parse_sdf_3d`) + ambiguity preservation. |
| `services/pdf_service.py` | Validation (`%PDF-`, size, page count, encryption, corrupt files), TXT/DOCX/PDF text extraction, RapidOCR/pytesseract hooks, chunking, 128-dim vector embeddings, and hard-deletion. |
| `services/questionnaire_service.py` | 76-question Categories A–J + custom question classifier and evidence-grounded execution engine. |
| `services/comprehensive_report.py` | ReportLab `BaseDocTemplate` 15-section + Appendix PDF generator with automatic Table of Contents, 2D molecular drawing, Clinical Trial Phase chart, and FAERS reaction chart. |

---

## 2. How the 3D NavBar Spring Physics & Bond Coupling Work

In `frontend/src/hooks/useMoleculePhysics.ts` and `frontend/src/types/molecule.ts`:

### Equations of Motion
Each navigation atom $i$ maintains a rest position $\mathbf{r}_{0,i}$, current position $\mathbf{r}_i$, and velocity $\mathbf{v}_i$:

1. **Restoring Harmonic Spring:**
   $$\mathbf{F}_{\text{rest}, i} = -k (\mathbf{r}_i - \mathbf{r}_{t,i}) - d \, \mathbf{v}_i$$
   where $\mathbf{r}_{t,i}$ adds subtle hover/active lift ($+0.14\text{ Y}, +0.28\text{ Z}$) and low-amplitude idle breathing.

2. **Distance-Preserving Covalent Bond Coupling:**
   For every edge $(i, j)$ with rest length $L_0 = \|\mathbf{r}_{0,j} - \mathbf{r}_{0,i}\|$ and instantaneous vector $\mathbf{u} = \mathbf{r}_j - \mathbf{r}_i$:
   $$\Delta L = \|\mathbf{u}\| - L_0, \qquad \mathbf{F}_{\text{bond}} = k_{\text{bond}} \, \Delta L \, \frac{\mathbf{u}}{\|\mathbf{u}\|}$$
   Applying $+\mathbf{F}_{\text{bond}}$ to atom $i$ and $-\mathbf{F}_{\text{bond}}$ to atom $j$ ensures pulling one atom smoothly tugs its bonded neighbors. Normalized stretch $|\Delta L| / 0.28$ drives bond color and cylinder thickness in `MoleculeNavCanvas.tsx`.

3. **Multi-Modal Impulses:**
   - **Pointer Proximity:** When the raycasted cursor enters `pointerRadius`, nearby atoms receive a smooth quadratic falloff force toward the pointer.
   - **Conformational Pulse (`triggerPulse`):** Activating a route sets `excitation = 1.0` and injects velocity on the clicked atom plus a damped `0.65` wave on 1-hop bonded neighbors.
   - **Scroll Shear:** Window scroll speed injects a traveling sine-wave impulse along the molecular backbone.
   - **Stability Safeguards:** Frame delta is clamped (`Math.min(delta, 0.05)`), all `THREE.Vector3` / `Quaternion` / `Color` scratch buffers are pre-allocated (zero GC churn per frame), and `prefers-reduced-motion` disables oscillations while preserving clear active/hover states.

### Tuning Constants (`DEFAULT_PHYSICS_CONFIG` in `frontend/src/types/molecule.ts`)
- **`stiffness` (`42.0`)**: Higher values snap atoms back faster; lower values make the bar floatier.
- **`damping` (`7.4`)**: Controls overshoot/bounce; increase if atoms oscillate too long after fast scrolling.
- **`bondStiffness` (`28.0`)**: Controls how strongly neighboring atoms follow a hovered or clicked atom.
- **`pointerRadius` (`2.35`) & `pointerStrength` (`5.5`)**: Tune cursor magnetic sensitivity.
- **`scrollImpulseScale` (`0.0028`)**: Adjusts scroll-wave amplitude.
- **`ambientAmplitude` (`0.022`) & `ambientFrequency` (`1.45`)**: Adjusts idle breathing motion.

---

## 3. Environment Configuration (`.env`)

Copy `.env.example` to `.env` and optionally supply keys (never exposed to the frontend):
- `PHARMANEX_OPENFDA_API_KEY` — Optional free OpenFDA key for higher rate limits
- `PHARMANEX_OPENALEX_API_KEY` — Optional free OpenAlex key
- `PHARMANEX_EPO_OPS_CONSUMER_KEY` / `PHARMANEX_EPO_OPS_CONSUMER_SECRET` — Official EPO Open Patent Services OAuth 2.0 credentials
- `PHARMANEX_OPENAI_API_KEY` — Optional LLM answer refinement (strictly grounded in retrieved evidence)
- `PHARMANEX_PUBMED_EMAIL` — Polite contact email for NCBI E-utilities & Crossref

---

## 4. API Reference Summary

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Service health and feature flags |
| `GET /api/compounds/search?q=` | Compound identity & ambiguity search |
| `GET /api/molecule/{compound}` | Resolved 3D SDF/conformer structure |
| `POST /api/chat` & `GET /api/chat/{id}/events` | Submit chat query & stream SSE lifecycle events |
| `POST /api/chat/{id}/cancel` | Cancel active multi-agent request |
| `POST /api/documents` / `GET` / `DELETE` | Upload, inspect pages, retry, or purge PDF/TXT/DOCX files |
| `GET /api/research/questionnaire/defaults` | Retrieve 10-category predefined questionnaire (A–J) |
| `POST /api/research/questions` & `POST /api/research/{id}/run` | Create & run predefined + custom questionnaire |
| `POST /api/research/{id}/report/generate` | Generate 15-section + Appendix PDF report |
| `GET /api/reports` & `GET /api/reports/{id}/download` | List & download saved PDF reports |
| `GET /api/providers/status` & `POST /api/providers/test` | View & run live health checks on all 13 external APIs |
