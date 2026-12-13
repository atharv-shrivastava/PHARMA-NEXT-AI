import React, { useState } from "react";
import {
  AlertTriangle,
  Atom,
  Clock,
  ExternalLink,
  FileText,
  History,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import {
  AgentResponsePayload,
  CompoundStructure,
  ConversationSummary,
  DocumentMetadata,
  ModuleId,
  NAV_NODES,
} from "../types";

interface ContextPanelProps {
  selectedModule: ModuleId;
  onSelectModule: (mod: ModuleId) => void;
  moduleData: AgentResponsePayload | null;
  moduleLoading: boolean;
  onRefreshModule: () => void;
  compoundStructure: CompoundStructure | null;
  documents: DocumentMetadata[];
  attachedDocIds: string[];
  onToggleAttachDoc: (docId: string) => void;
  onUploadFiles: (files: FileList) => void;
  onDeleteDoc: (docId: string) => void;
  onRetryDoc: (docId: string) => void;
  onOpenPdfPage: (docId: string, pageNumber: number) => void;
  conversations: ConversationSummary[];
  onSelectConversation: (convId: string) => void;
}

type PanelViewMode = "module" | "compound" | "history";

export const ContextPanel: React.FC<ContextPanelProps> = ({
  selectedModule,
  onSelectModule,
  moduleData,
  moduleLoading,
  onRefreshModule,
  compoundStructure,
  documents,
  attachedDocIds,
  onToggleAttachDoc,
  onUploadFiles,
  onDeleteDoc,
  onRetryDoc,
  onOpenPdfPage,
  conversations,
  onSelectConversation,
}) => {
  const [viewMode, setViewMode] = useState<PanelViewMode>("module");
  const activeNode = NAV_NODES.find((n) => n.id === selectedModule)!;

  return (
    <aside className="context-card" aria-label="Module Context Panel">
      <div className="context-tabs">
        <button
          type="button"
          className={`pill-btn ${viewMode === "module" ? "active" : ""}`}
          onClick={() => setViewMode("module")}
        >
          <span>{activeNode.label}</span>
        </button>
        <button
          type="button"
          className={`pill-btn ${viewMode === "compound" ? "active" : ""}`}
          onClick={() => setViewMode("compound")}
        >
          <Atom size={13} />
          Compound Chemistry
        </button>
        <button
          type="button"
          className={`pill-btn ${viewMode === "history" ? "active" : ""}`}
          onClick={() => setViewMode("history")}
        >
          <History size={13} />
          History ({conversations.length})
        </button>
      </div>

      <div className="context-body">
        {viewMode === "compound" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: "var(--accent-primary)" }}>
              Canonical Compound Model
            </h3>
            {!compoundStructure ? (
              <div className="record-card" style={{ color: "var(--text-secondary)", fontSize: "0.85rem" }}>
                Search and select a compound in the top bar to inspect its validated chemical formula, registry identifiers, SMILES, and 3D conformer geometry.
              </div>
            ) : (
              <div className="record-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{compoundStructure.canonical_name}</strong>
                  <span className="trust-badge trust-live">Validated Record</span>
                </div>
                <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                  <div>Formula: <strong>{compoundStructure.formula}</strong></div>
                  <div>Molecular Weight: {compoundStructure.molecular_weight ?? "N/A"} g/mol</div>
                  <div>PubChem CID: {compoundStructure.pubchem_cid ?? "N/A"}</div>
                  <div>Source: {compoundStructure.structure_source}</div>
                  <div>3D Conformer: {compoundStructure.conformer_available ? `${compoundStructure.atoms.length} atoms / ${compoundStructure.bonds.length} bonds` : "Metadata only"}</div>
                </div>
                {compoundStructure.smiles && (
                  <div style={{ fontSize: "0.75rem", wordBreak: "break-all", color: "var(--accent-blue)" }}>
                    SMILES: <code>{compoundStructure.smiles}</code>
                  </div>
                )}
                {compoundStructure.inchi_key && (
                  <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
                    InChIKey: <code>{compoundStructure.inchi_key}</code>
                  </div>
                )}
                {compoundStructure.stereochemistry_note && (
                  <div style={{ fontSize: "0.76rem", color: "var(--accent-amber)" }}>
                    {compoundStructure.stereochemistry_note}
                  </div>
                )}
                <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                  Chemistry Integrity Rule: Canonical atom/bond topology is kept strictly separate from the 6-node navigation graph and chat animations.
                </div>
              </div>
            )}
          </div>
        )}

        {viewMode === "history" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: "#5eead4" }}>
              Workspace Conversations
            </h3>
            {conversations.length === 0 ? (
              <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                No saved conversations in this workspace yet.
              </div>
            ) : (
              conversations.map((c) => (
                <button
                  key={c.conversation_id}
                  type="button"
                  className="record-card"
                  style={{ textAlign: "left", cursor: "pointer" }}
                  onClick={() => onSelectConversation(c.conversation_id)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <strong style={{ fontSize: "0.86rem" }}>{c.title}</strong>
                    <span style={{ fontSize: "0.72rem", color: "var(--text-secondary)" }}>
                      {c.message_count} msgs
                    </span>
                  </div>
                  <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
                    {c.selected_compound_name || "General"} •{" "}
                    <Clock size={11} style={{ verticalAlign: "middle" }} />{" "}
                    {c.updated_at.slice(0, 16).replace("T", " ")}
                  </div>
                </button>
              ))
            )}
          </div>
        )}

        {viewMode === "module" && (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: "1rem", color: activeNode.color }}>
                  {activeNode.moduleTitle}
                </h3>
                <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>
                  {activeNode.shortDescription}
                </div>
              </div>
              {selectedModule !== "internal_knowledge" && (
                <button
                  type="button"
                  className="pill-btn"
                  onClick={onRefreshModule}
                  disabled={moduleLoading}
                >
                  <RefreshCw size={12} />
                  {moduleLoading ? "Loading..." : "Refresh"}
                </button>
              )}
            </div>

            {/* Module selector pills for small screens / quick switching */}
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
              {NAV_NODES.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  className={`pill-btn ${selectedModule === n.id ? "active" : ""}`}
                  style={{ padding: "3px 8px", fontSize: "0.7rem" }}
                  onClick={() => onSelectModule(n.id)}
                >
                  {n.label}
                </button>
              ))}
            </div>

            {activeNode.isMockDefault && (
              <div className="mock-banner" role="note">
                <strong><AlertTriangle size={13} style={{ verticalAlign: "middle" }} /> SAMPLE / MOCK ADAPTER:</strong>{" "}
                Data shown in {activeNode.label} comes from a synthetic demo adapter until licensed/official credentials are configured. Excluded from verified real-world conclusions.
              </div>
            )}

            {selectedModule === "internal_knowledge" ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong style={{ fontSize: "0.86rem" }}>
                    Workspace PDF Library ({documents.length})
                  </strong>
                  <label className="pill-btn" style={{ cursor: "pointer" }}>
                    <Upload size={12} />
                    Upload PDF
                    <input
                      type="file"
                      accept=".pdf,.txt,.docx,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                      multiple
                      style={{ display: "none" }}
                      onChange={(e) => {
                        if (e.target.files && e.target.files.length > 0) {
                          onUploadFiles(e.target.files);
                          e.target.value = "";
                        }
                      }}
                    />
                  </label>
                </div>

                {documents.length === 0 ? (
                  <div className="record-card" style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                    No PDFs uploaded in this workspace yet. Upload a formulation, clinical, or regulatory PDF to index it with page-level citations.
                  </div>
                ) : (
                  documents.map((doc) => {
                    const attached = attachedDocIds.includes(doc.document_id);
                    return (
                      <div key={doc.document_id} className="record-card">
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                          <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                            <FileText size={14} color="#7dd3fc" />
                            <strong style={{ fontSize: "0.84rem", overflow: "hidden", textOverflow: "ellipsis" }}>
                              {doc.filename}
                            </strong>
                          </div>
                          <span
                            className={`trust-badge ${
                              doc.ingestion_status === "indexed"
                                ? "trust-uploaded"
                                : doc.ingestion_status === "failed"
                                ? "trust-unavailable"
                                : "trust-mock"
                            }`}
                          >
                            {doc.ingestion_status}
                          </span>
                        </div>
                        <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
                          {doc.page_count} pages • {doc.chunk_count} chunks • OCR: {doc.ocr_status}
                        </div>
                        {doc.error_message && (
                          <div style={{ fontSize: "0.75rem", color: "#fda4af" }}>{doc.error_message}</div>
                        )}
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                          <button
                            type="button"
                            className={`pill-btn ${attached ? "active" : ""}`}
                            style={{ padding: "3px 9px", fontSize: "0.72rem" }}
                            onClick={() => onToggleAttachDoc(doc.document_id)}
                            disabled={doc.ingestion_status !== "indexed"}
                          >
                            {attached ? "Selected in Chat ✓" : "Use in Chat"}
                          </button>
                          <button
                            type="button"
                            className="pill-btn"
                            style={{ padding: "3px 9px", fontSize: "0.72rem" }}
                            onClick={() => onOpenPdfPage(doc.document_id, 1)}
                          >
                            Inspect Pages
                          </button>
                          {doc.ingestion_status === "failed" && (
                            <button
                              type="button"
                              className="pill-btn"
                              style={{ padding: "3px 9px", fontSize: "0.72rem" }}
                              onClick={() => onRetryDoc(doc.document_id)}
                            >
                              Retry
                            </button>
                          )}
                          <button
                            type="button"
                            className="pill-btn"
                            style={{ padding: "3px 9px", fontSize: "0.72rem", color: "#fda4af" }}
                            onClick={() => onDeleteDoc(doc.document_id)}
                            aria-label={`Delete ${doc.filename}`}
                          >
                            <Trash2 size={12} />
                            Delete
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            ) : moduleLoading ? (
              <div className="record-card" style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                Retrieving {activeNode.label} records...
              </div>
            ) : moduleData ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {moduleData.error_details && (
                  <div className="record-card" style={{ borderColor: "rgba(244,63,94,0.45)" }}>
                    <span className="trust-badge trust-unavailable">{moduleData.status}</span>
                    <div style={{ fontSize: "0.8rem", color: "#fda4af" }}>
                      {moduleData.error_details}
                    </div>
                  </div>
                )}

                {moduleData.evidence_snippets.length === 0 && !moduleData.error_details && (
                  <div className="record-card" style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                    No matching records returned in {activeNode.label} for query &ldquo;{moduleData.query}&rdquo;.
                  </div>
                )}

                {moduleData.evidence_snippets.map((ev) => (
                  <div key={ev.evidence_id} className="record-card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                      <strong style={{ fontSize: "0.82rem" }}>{ev.source_name}</strong>
                      <span className={`trust-badge trust-${ev.data_status}`}>{ev.data_status}</span>
                    </div>
                    <div style={{ fontSize: "0.82rem", color: "var(--text-primary)" }}>{ev.claim}</div>
                    <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>{ev.excerpt}</div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.7rem", color: "var(--text-muted)" }}>
                      <span>Published: {ev.published_at || "N/A"}</span>
                      <span>Retrieved: {ev.retrieved_at.slice(0, 10)}</span>
                    </div>
                    {ev.source_url && (
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noreferrer noopener"
                        style={{ fontSize: "0.74rem", color: "var(--accent-blue)", display: "inline-flex", alignItems: "center", gap: 4 }}
                      >
                        Open source record <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <div className="record-card" style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                Search and select a compound in the top bar to load live {activeNode.label} intelligence.
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
};
