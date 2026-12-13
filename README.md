# PharmaNex AI — Pharmaceutical Research & Molecular Intelligence Workspace

PharmaNex AI is a full-stack pharmaceutical research workspace combining:
- A **living 3D Molecular Navigation Bar** (React Three Fiber + Three.js spring-mass & covalent bond-coupling physics) across all 9 PharmaNex views and research domains.
- A **Central 3D Compound Viewer** rendering real PubChem SDF 3D conformers (Metformin, Caffeine, Aspirin, Acetaminophen, Ibuprofen, Atorvastatin, plus live PubChem lookup) with atom/bond inspection and SSE-synchronized research animations.
- A **Light / Editorial Lab & Dark / Technical Theme** switcher persisted in `localStorage` with zero-flash load.
- **Six Specialist Research Agents** coordinated concurrently by **`MasterAgent`** + **13 Public Biomedical & Regulatory Provider Adapters**.
- **Document Intelligence (PDF, TXT, DOCX)** with validation, OCR fallback detection, chunk embeddings, page-level citations, and workspace isolation.
- **API-Driven 76-Question Pharmaceutical Questionnaire (A–J) + Custom Questions** and **Automated 15-Section + Appendix PDF Report Generation** with ReportLab charts, 2D molecular projections, and automatic Table of Contents.

---

## Quickstart & Run Commands

### Prerequisites
- Python **3.11+** (tested on Python 3.13.15)
- Node.js **20+** & `pnpm` (or `npm`)

### 1. First-Time Install

**Backend (Python virtualenv + dependencies):**
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

**Frontend (React, Three.js, React Three Fiber, Drei):**
```powershell
pnpm --dir frontend install
pnpm --dir frontend build
```

### 2. Run Locally

**Option A — Single Server (Backend API + Built Production UI):**
```powershell
backend\.venv\Scripts\uvicorn app.main:app --app-dir backend --port 8000
```
Open **http://127.0.0.1:8000** in your browser.

**Option B — Development Mode (Hot Reload Frontend + Backend):**
- Terminal 1 (Backend API):
  ```powershell
  backend\.venv\Scripts\uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- Terminal 2 (Frontend Vite Dev Server):
  ```powershell
  pnpm --dir frontend dev
  ```
  Open **http://127.0.0.1:5173**.

### 3. Run Tests & Type Check
```powershell
# Backend acceptance & edge-case tests (9 tests)
backend\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests\test_pharmanex.py -v

# Frontend TypeScript check & production build
pnpm --dir frontend build
```

---

## Detailed Documentation
See [docs/ARCHITECTURE_AND_GUIDE.md](docs/ARCHITECTURE_AND_GUIDE.md) for:
- Complete system architecture and file map
- **Spring Physics & Covalent Bond Coupling Tuning Guide** (`useMoleculePhysics.ts` / `DEFAULT_PHYSICS_CONFIG`)
- External API provider catalog & reliability rules
- Questionnaire & 15-section PDF report specification
- Full REST + SSE API reference & `.env` configuration
