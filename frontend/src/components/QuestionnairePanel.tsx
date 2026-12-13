import React, { useEffect, useState } from "react";
import {
  CheckSquare,
  Download,
  Edit3,
  FileBarChart2,
  Loader2,
  Play,
  Plus,
  Square,
  Trash2,
  ExternalLink,
} from "lucide-react";
import {
  createResearchQuestionnaire,
  DefaultQuestionnaireCategory,
  deleteSavedReport,
  fetchDefaultQuestionnaire,
  generateComprehensiveReport,
  getComprehensiveDownloadUrl,
  listSavedReports,
  ResearchRunPayload,
  runResearchQuestionnaire,
  SavedReportSummary,
} from "../api";
import { CompoundSummary } from "../types";

interface QuestionnairePanelProps {
  selectedCompound: CompoundSummary | null;
  attachedDocIds: string[];
  onStartResearchLifecycle: () => void;
  onFinishResearchLifecycle: (ok: boolean) => void;
}

interface CustomDraft {
  id: string;
  category: string;
  question_text: string;
}

export const QuestionnairePanel: React.FC<QuestionnairePanelProps> = ({
  selectedCompound,
  attachedDocIds,
  onStartResearchLifecycle,
  onFinishResearchLifecycle,
}) => {
  const [categories, setCategories] = useState<DefaultQuestionnaireCategory[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [customQuestions, setCustomQuestions] = useState<CustomDraft[]>([]);
  const [customText, setCustomText] = useState("");
  const [customCat, setCustomCat] = useState("E");
  const [editingId, setEditingId] = useState<string | null>(null);

  const [running, setRunning] = useState(false);
  const [generatingPdf, setGeneratingPdf] = useState(false);
  const [activeRun, setActiveRun] = useState<ResearchRunPayload | null>(null);
  const [savedReports, setSavedReports] = useState<SavedReportSummary[]>([]);
  const [previewReport, setPreviewReport] = useState<SavedReportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDefaultQuestionnaire()
      .then((cats) => {
        setCategories(cats);
        const allIds = new Set<string>();
        cats.forEach((c) => c.questions.forEach((q) => allIds.add(q.question_id)));
        setSelectedIds(allIds);
      })
      .catch((e: Error) => setError(e.message));

    listSavedReports().then(setSavedReports).catch(() => {});
  }, []);

  const toggleAll = (select: boolean) => {
    if (!select) {
      setSelectedIds(new Set());
      return;
    }
    const allIds = new Set<string>();
    categories.forEach((c) => c.questions.forEach((q) => allIds.add(q.question_id)));
    setSelectedIds(allIds);
  };

  const toggleCategory = (cat: DefaultQuestionnaireCategory) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      const allInCat = cat.questions.every((q) => next.has(q.question_id));
      cat.questions.forEach((q) => {
        if (allInCat) next.delete(q.question_id);
        else next.add(q.question_id);
      });
      return next;
    });
  };

  const toggleQuestion = (qid: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(qid)) next.delete(qid);
      else next.add(qid);
      return next;
    });
  };

  const handleSaveCustomQuestion = () => {
    const clean = customText.trim();
    if (!clean) return;
    if (editingId) {
      setCustomQuestions((prev) =>
        prev.map((q) => (q.id === editingId ? { ...q, category: customCat, question_text: clean } : q))
      );
      setEditingId(null);
    } else {
      setCustomQuestions((prev) => [
        ...prev,
        { id: `c-${Date.now()}`, category: customCat, question_text: clean },
      ]);
    }
    setCustomText("");
  };

  const handleRunResearch = async () => {
    if (!selectedCompound) {
      setError("Please search and select a compound in the top bar before running the questionnaire.");
      return;
    }
    const compoundName = selectedCompound.canonical_name;
    setRunning(true);
    setError(null);
    onStartResearchLifecycle();
    try {
      const created = await createResearchQuestionnaire({
        compound_id: selectedCompound.compound_id,
        compound_name: compoundName,
        selected_question_ids: Array.from(selectedIds),
        custom_questions: customQuestions.map((c) => ({
          category: c.category,
          question_text: c.question_text,
        })),
        document_ids: attachedDocIds,
      });
      const completed = await runResearchQuestionnaire(created.research_id);
      setActiveRun(completed);
      onFinishResearchLifecycle(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run questionnaire.");
      onFinishResearchLifecycle(false);
    } finally {
      setRunning(false);
    }
  };

  const handleGeneratePdf = async () => {
    if (!activeRun) return;
    setGeneratingPdf(true);
    setError(null);
    try {
      const report = await generateComprehensiveReport(activeRun.research_id);
      setSavedReports((prev) => [report, ...prev]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate PDF report.");
    } finally {
      setGeneratingPdf(false);
    }
  };

  const handleDeleteReport = async (id: string) => {
    await deleteSavedReport(id);
    setSavedReports((prev) => prev.filter((r) => r.report_id !== id));
  };

  return (
    <div style={{ maxWidth: 1280, margin: "0 auto", padding: "18px 22px 40px", display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="record-card" style={{ padding: 16 }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: "1.12rem" }}>
              Pharmaceutical Research Questionnaire —{" "}
              <span style={{ color: "var(--accent-primary)" }}>
                {selectedCompound?.canonical_name || "Select a compound above"}
              </span>
            </h2>
            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)", marginTop: 3 }}>
              Coordinates all 6 specialist agents + PubChem, RxNorm, ChEMBL, Open Targets, OpenFDA, DailyMed, RCSB PDB &amp; AlphaFold.
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button type="button" className="pill-btn" onClick={() => toggleAll(true)}>
              Select All ({categories.reduce((acc, c) => acc + c.questions.length, 0)})
            </button>
            <button type="button" className="pill-btn" onClick={() => toggleAll(false)}>
              Deselect All
            </button>
            <button
              type="button"
              className="send-btn"
              disabled={!selectedCompound || running || (selectedIds.size === 0 && customQuestions.length === 0)}
              onClick={() => void handleRunResearch()}
            >
              {running ? <Loader2 size={15} /> : <Play size={15} />}
              {running ? "Running Multi-Agent Research..." : `Run Research (${selectedIds.size + customQuestions.length} Qs)`}
            </button>
            {activeRun && activeRun.status === "completed" && (
              <button
                type="button"
                className="pill-btn active"
                disabled={generatingPdf}
                onClick={() => void handleGeneratePdf()}
              >
                <FileBarChart2 size={14} />
                {generatingPdf ? "Rendering PDF..." : "Generate PDF Report"}
              </button>
            )}
          </div>
        </div>

        {error && (
          <div style={{ color: "var(--accent-rose)", fontSize: "0.82rem", marginTop: 8 }}>{error}</div>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "minmax(300px, 1fr) minmax(360px, 1.3fr)", gap: 16 }}>
        {/* Left: Category & Custom Question Builder */}
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="record-card" style={{ padding: 14 }}>
            <strong style={{ fontSize: "0.9rem" }}>Add Custom Research Question</strong>
            <textarea
              className="composer-textarea"
              style={{ minHeight: 68 }}
              placeholder="e.g., Can extended-release Metformin improve adherence compared with immediate-release formulations?"
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
            />
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <select
                className="workspace-select"
                value={customCat}
                onChange={(e) => setCustomCat(e.target.value)}
              >
                {categories.map((c) => (
                  <option key={c.category_id} value={c.category_id}>
                    {c.category_id}. {c.title}
                  </option>
                ))}
              </select>
              <button type="button" className="pill-btn active" onClick={handleSaveCustomQuestion}>
                <Plus size={13} />
                {editingId ? "Update Question" : "Add Question"}
              </button>
            </div>

            {customQuestions.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 8 }}>
                {customQuestions.map((cq) => (
                  <div key={cq.id} className="record-card" style={{ background: "var(--bg-elevated)", padding: 8 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                      <span className="trust-badge trust-derived">CUSTOM ({cq.category})</span>
                      <div style={{ display: "flex", gap: 6 }}>
                        <button
                          type="button"
                          className="pill-btn"
                          style={{ padding: "2px 6px" }}
                          onClick={() => {
                            setEditingId(cq.id);
                            setCustomCat(cq.category);
                            setCustomText(cq.question_text);
                          }}
                        >
                          <Edit3 size={11} />
                        </button>
                        <button
                          type="button"
                          className="pill-btn"
                          style={{ padding: "2px 6px", color: "var(--accent-rose)" }}
                          onClick={() => setCustomQuestions((p) => p.filter((x) => x.id !== cq.id))}
                        >
                          <Trash2 size={11} />
                        </button>
                      </div>
                    </div>
                    <div style={{ fontSize: "0.82rem" }}>{cq.question_text}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="record-card" style={{ padding: 14, maxHeight: 540, overflowY: "auto" }}>
            <strong style={{ fontSize: "0.9rem" }}>Standard Research Categories (A–J)</strong>
            {categories.map((cat) => {
              const allChecked = cat.questions.every((q) => selectedIds.has(q.question_id));
              return (
                <div key={cat.category_id} style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 8, marginTop: 6 }}>
                  <button
                    type="button"
                    onClick={() => toggleCategory(cat)}
                    style={{
                      background: "none",
                      border: "none",
                      cursor: "pointer",
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      fontWeight: 600,
                      fontSize: "0.84rem",
                      padding: 0,
                    }}
                  >
                    {allChecked ? <CheckSquare size={15} color="var(--accent-primary)" /> : <Square size={15} />}
                    <span>
                      {cat.category_id}. {cat.title}
                    </span>
                  </button>
                  <div style={{ fontSize: "0.72rem", color: "var(--text-secondary)", marginLeft: 23, marginBottom: 4 }}>
                    Primary source: {cat.primary_source}
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4, marginLeft: 23 }}>
                    {cat.questions.map((q) => (
                      <label key={q.question_id} style={{ display: "flex", gap: 6, fontSize: "0.78rem", cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={selectedIds.has(q.question_id)}
                          onChange={() => toggleQuestion(q.question_id)}
                        />
                        <span>{q.question_text}</span>
                      </label>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Executed Question Answers & Saved PDF Reports */}
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="record-card" style={{ padding: 14 }}>
            <strong style={{ fontSize: "0.9rem" }}>
              Generated PDF Reports ({savedReports.length})
            </strong>
            {savedReports.length === 0 ? (
              <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                Run the questionnaire and click <strong>Generate PDF Report</strong> to create a multi-section evidence report.
              </div>
            ) : (
              savedReports.map((rep) => (
                <div key={rep.report_id} className="record-card" style={{ background: "var(--bg-elevated)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: "0.84rem" }}>{rep.title}</strong>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="pill-btn active"
                        style={{ padding: "4px 10px" }}
                        onClick={() => setPreviewReport(rep)}
                      >
                        Preview PDF
                      </button>
                      <a
                        href={getComprehensiveDownloadUrl(rep.report_id)}
                        download={`PharmaNex_${rep.compound_name || "Report"}_${rep.report_id}.pdf`}
                        className="pill-btn"
                        style={{ textDecoration: "none", padding: "4px 10px" }}
                      >
                        <Download size={12} />
                        Download
                      </a>
                      <button
                        type="button"
                        className="pill-btn"
                        style={{ color: "var(--accent-rose)", padding: "4px 8px" }}
                        onClick={() => void handleDeleteReport(rep.report_id)}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                  <div style={{ fontSize: "0.73rem", color: "var(--text-secondary)" }}>
                    {rep.question_count ?? "?"} questions • {rep.evidence_count ?? "?"} evidence items • {rep.generated_at.slice(0, 19)} UTC
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="record-card" style={{ padding: 14, maxHeight: 580, overflowY: "auto" }}>
            <strong style={{ fontSize: "0.9rem" }}>
              Question-by-Question Answer Review {activeRun ? `(${activeRun.questions.length})` : ""}
            </strong>
            {!activeRun ? (
              <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                Select questions on the left and click <strong>Run Research</strong> to inspect grounded answers, citations, confidence, and limitations.
              </div>
            ) : (
              activeRun.questions.map((q) => (
                <div key={q.question_id} className="record-card" style={{ background: "var(--bg-elevated)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: "0.83rem" }}>
                      [{q.question_id}] {q.question_text}
                    </strong>
                    <div style={{ display: "flex", gap: 4 }}>
                      {q.question_type === "user_added" && (
                        <span className="trust-badge trust-derived">CUSTOM</span>
                      )}
                      <span
                        className={`trust-badge ${
                          q.execution_status === "answered"
                            ? "trust-live"
                            : q.execution_status === "partially_answered"
                            ? "trust-mock"
                            : "trust-unavailable"
                        }`}
                      >
                        {q.execution_status}
                      </span>
                    </div>
                  </div>
                  <div style={{ fontSize: "0.82rem", lineHeight: 1.5 }}>{q.answer}</div>
                  {q.citations.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {q.citations.map((c, idx) =>
                        c.url ? (
                          <a
                            key={idx}
                            href={c.url}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="citation-btn"
                            style={{ textDecoration: "none" }}
                          >
                            <ExternalLink size={11} />
                            {c.label}
                          </a>
                        ) : (
                          <span key={idx} className="citation-btn">
                            {c.label}
                          </span>
                        )
                      )}
                    </div>
                  )}
                  <div style={{ fontSize: "0.72rem", color: "var(--text-secondary)" }}>
                    Confidence: <strong>{q.confidence}</strong> • Limitations: {q.limitations || "Standard source limits."}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {previewReport && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="PDF Report Preview">
          <div className="modal-panel" style={{ width: "min(980px, 100%)", height: "88vh" }}>
            <div className="modal-header">
              <strong>{previewReport.title}</strong>
              <div style={{ display: "flex", gap: 8 }}>
                <a
                  href={getComprehensiveDownloadUrl(previewReport.report_id)}
                  download={`PharmaNex_${previewReport.compound_name || "Report"}_${previewReport.report_id}.pdf`}
                  className="send-btn"
                  style={{ textDecoration: "none", padding: "6px 12px", fontSize: "0.8rem" }}
                >
                  <Download size={13} />
                  Download PDF
                </a>
                <button type="button" className="pill-btn" onClick={() => setPreviewReport(null)}>
                  Close
                </button>
              </div>
            </div>
            <iframe
              title="PDF Report Preview"
              src={getComprehensiveDownloadUrl(previewReport.report_id)}
              style={{ width: "100%", flex: 1, border: "none", background: "#fff" }}
            />
          </div>
        </div>
      )}
    </div>
  );
};
