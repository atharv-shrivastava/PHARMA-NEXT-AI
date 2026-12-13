import React, { useRef, useState } from "react";
import {
  FileText,
  Paperclip,
  Send,
  Square,
  ExternalLink,
  FileBarChart2,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Loader2,
  RefreshCw,
  Download,
  Eye,
  X,
} from "lucide-react";
import { getComprehensiveDownloadUrl } from "../api";
import {
  AgentRunSummary,
  ChatMessage,
  DocumentMetadata,
  EvidenceEnvelope,
  ModuleId,
  ResponseMode,
  SourceScope,
} from "../types";

export interface PendingUpload {
  tempId: string;
  filename: string;
  sizeBytes: number;
  progress: number;
  status: "uploading" | "failed";
  error?: string;
}

interface ChatWorkspaceProps {
  messages: ChatMessage[];
  streamingText: string;
  isStreaming: boolean;
  activeRuns: AgentRunSummary[];
  attachedDocs: DocumentMetadata[];
  pendingUploads: PendingUpload[];
  sourceScope: SourceScope;
  responseMode: ResponseMode;
  onChangeSourceScope: (scope: SourceScope) => void;
  onChangeResponseMode: (mode: ResponseMode) => void;
  onUploadFiles: (files: FileList) => void;
  onRemoveAttachedDoc: (docId: string) => void;
  onRetryDoc: (docId: string) => void;
  onDismissPending: (tempId: string) => void;
  onSubmitQuestion: (question: string) => Promise<void>;
  onCancelStream: () => void;
  onOpenPdfCitation: (docId: string, pageNumber: number) => void;
  onOpenModule: (mod: ModuleId) => void;
  onGenerateReport: (requestId: string, conversationId: string) => void;
}

const EXAMPLE_PROMPTS = [
  "What clinical evidence exists for this compound?",
  "Give a full portfolio overview across trials, literature, patents, market, and supply.",
  "Summarise the formulation risks in this PDF.",
  "Compare the uploaded report with published literature.",
  "Show me what is known and what is missing.",
];

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={i}
          style={{
            background: "rgba(148,163,184,0.16)",
            padding: "1px 5px",
            borderRadius: 4,
            fontSize: "0.82em",
          }}
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

const MarkdownContent: React.FC<{ content: string }> = ({ content }) => {
  const lines = content.split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("### ")) {
      blocks.push(<h3 key={i}>{renderInline(line.slice(4))}</h3>);
      i++;
    } else if (line.startsWith("> ")) {
      blocks.push(<blockquote key={i}>{renderInline(line.slice(2))}</blockquote>);
      i++;
    } else if (line.startsWith("|") && i + 1 < lines.length && lines[i + 1].startsWith("| ---")) {
      const headers = line
        .split("|")
        .slice(1, -1)
        .map((c) => c.trim());
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        rows.push(
          lines[i]
            .split("|")
            .slice(1, -1)
            .map((c) => c.trim())
        );
        i++;
      }
      blocks.push(
        <table key={`tbl-${i}`}>
          <thead>
            <tr>
              {headers.map((h, idx) => (
                <th key={idx}>{renderInline(h)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, rIdx) => (
              <tr key={rIdx}>
                {r.map((cell, cIdx) => (
                  <td key={cIdx}>{renderInline(cell)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
    } else if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].startsWith("- ")) {
        items.push(lines[i].slice(2));
        i++;
      }
      blocks.push(
        <ul key={`ul-${i}`} style={{ paddingLeft: 18, margin: "6px 0" }}>
          {items.map((it, idx) => (
            <li key={idx}>{renderInline(it)}</li>
          ))}
        </ul>
      );
    } else if (line.trim() === "---") {
      blocks.push(<hr key={i} style={{ borderColor: "var(--border-subtle)", margin: "10px 0" }} />);
      i++;
    } else if (line.trim() === "") {
      i++;
    } else {
      blocks.push(
        <p key={i} style={{ margin: "6px 0" }}>
          {renderInline(line)}
        </p>
      );
      i++;
    }
  }
  return <div className="msg-body">{blocks}</div>;
};

export const ChatWorkspace: React.FC<ChatWorkspaceProps> = ({
  messages,
  streamingText,
  isStreaming,
  activeRuns,
  attachedDocs,
  pendingUploads,
  sourceScope,
  responseMode,
  onChangeSourceScope,
  onChangeResponseMode,
  onUploadFiles,
  onRemoveAttachedDoc,
  onRetryDoc,
  onDismissPending,
  onSubmitQuestion,
  onCancelStream,
  onOpenPdfCitation,
  onOpenModule,
  onGenerateReport,
}) => {
  const [input, setInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [previewPdfUrl, setPreviewPdfUrl] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || isStreaming || submitting) return;
    setSubmitting(true);
    setInput("");
    try {
      await onSubmitQuestion(trimmed);
    } finally {
      setSubmitting(false);
    }
  };

  const renderCitationButton = (ev: EvidenceEnvelope) => {
    const loc = ev.document_location;
    if (loc) {
      return (
        <button
          key={ev.evidence_id}
          type="button"
          className="citation-btn"
          onClick={() => onOpenPdfCitation(loc.document_id, loc.page_number || 1)}
        >
          <FileText size={12} color="#7dd3fc" />
          <span>
            {loc.filename} (p. {loc.page_number || 1})
          </span>
          <span className="trust-badge trust-uploaded">PDF</span>
        </button>
      );
    }
    if (ev.source_url) {
      return (
        <a
          key={ev.evidence_id}
          href={ev.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="citation-btn"
          style={{ textDecoration: "none" }}
        >
          <ExternalLink size={12} color="#6ee7b7" />
          <span>{ev.source_id || ev.source_name}</span>
          <span className={`trust-badge trust-${ev.data_status}`}>{ev.data_status}</span>
        </a>
      );
    }
    return (
      <button
        key={ev.evidence_id}
        type="button"
        className="citation-btn"
        onClick={() => onOpenModule(ev.module_id as ModuleId)}
      >
        <span>{ev.source_id || ev.source_name}</span>
        <span className={`trust-badge trust-${ev.data_status}`}>{ev.data_status}</span>
      </button>
    );
  };

  return (
    <section className="chat-card" aria-label="AI Research Chat Workspace">
      <div className="chat-messages">
        {messages.length === 0 && !isStreaming && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ fontSize: "0.88rem", color: "var(--text-secondary)" }}>
              Ask a compound or research question, attach documents (PDF, TXT, DOCX), or pick a prompt below:
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {EXAMPLE_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  className="pill-btn"
                  style={{ fontSize: "0.76rem", textAlign: "left" }}
                  onClick={() => setInput(p)}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <article
            key={msg.message_id}
            className={`msg-bubble ${msg.role === "user" ? "msg-user" : "msg-assistant"}`}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                fontSize: "0.72rem",
                color: "var(--text-secondary)",
                marginBottom: 6,
              }}
            >
              <span>{msg.role === "user" ? "Researcher" : "PharmaNex MasterAgent"}</span>
              {msg.role === "assistant" && msg.request_id && msg.completion_status === "completed" && (
                <button
                  type="button"
                  className="pill-btn"
                  style={{ padding: "3px 9px", fontSize: "0.72rem" }}
                  onClick={() => onGenerateReport(msg.request_id!, msg.conversation_id)}
                >
                  <FileBarChart2 size={12} />
                  View &amp; Export Report
                </button>
              )}
            </div>

            {msg.role === "user" ? (
              <div style={{ whiteSpace: "pre-wrap", fontSize: "0.9rem" }}>{msg.content}</div>
            ) : (
              <>
                <MarkdownContent content={msg.content || "_Waiting for evidence..._"} />
                {msg.metadata?.generated_report && (
                  <div
                    style={{
                      marginTop: 10,
                      padding: "10px 12px",
                      borderRadius: 10,
                      border: "1px solid var(--border-strong)",
                      background: "var(--surface-1)",
                      display: "flex",
                      flexWrap: "wrap",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                    }}
                  >
                    <div style={{ minWidth: 200 }}>
                      <div style={{ fontSize: "0.84rem", fontWeight: 600, color: "var(--text-primary)" }}>
                        {msg.metadata.generated_report.title}
                      </div>
                      <div style={{ fontSize: "0.74rem", color: "var(--text-secondary)", marginTop: 2 }}>
                        {msg.metadata.generated_report.compound_name ? `${msg.metadata.generated_report.compound_name} • ` : ""}
                        {msg.metadata.generated_report.question_count ?? 76} questions •{" "}
                        {msg.metadata.generated_report.evidence_count ?? 0} citations
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="pill-btn"
                        style={{ padding: "5px 10px", fontSize: "0.75rem" }}
                        onClick={() =>
                          setPreviewPdfUrl(
                            getComprehensiveDownloadUrl(msg.metadata!.generated_report!.report_id)
                          )
                        }
                      >
                        <Eye size={13} />
                        Preview PDF
                      </button>
                      <a
                        className="pill-btn pill-btn-active"
                        style={{ padding: "5px 10px", fontSize: "0.75rem", textDecoration: "none" }}
                        href={getComprehensiveDownloadUrl(msg.metadata.generated_report.report_id)}
                        download
                      >
                        <Download size={13} />
                        Download PDF
                      </a>
                    </div>
                  </div>
                )}
                {msg.metadata?.evidence && msg.metadata.evidence.length > 0 && (
                  <div className="citation-strip" aria-label="Evidence citations">
                    {msg.metadata.evidence.slice(0, 10).map(renderCitationButton)}
                  </div>
                )}
              </>
            )}
          </article>
        ))}

        {isStreaming && (
          <article className="msg-bubble msg-assistant" aria-live="polite">
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 8 }}>
              {activeRuns.map((run) => (
                <span key={run.module_id} className="lifecycle-badge" style={{ fontSize: "0.72rem" }}>
                  {run.status === "running" && <Loader2 size={12} />}
                  {run.status === "completed" && <CheckCircle2 size={12} color="#10b981" />}
                  {(run.status === "failed" || run.status === "timeout" || run.status === "unavailable") && (
                    <AlertTriangle size={12} color="#f43f5e" />
                  )}
                  <span>{run.agent_name}</span>
                  <span style={{ color: "var(--text-secondary)" }}>({run.status})</span>
                </span>
              ))}
            </div>
            {streamingText ? (
              <MarkdownContent content={streamingText} />
            ) : (
              <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                MasterAgent is coordinating specialist agents concurrently...
              </div>
            )}
          </article>
        )}
      </div>

      {/* Composer */}
      <div className="composer-wrap">
        {(attachedDocs.length > 0 || pendingUploads.length > 0) && (
          <div className="attachment-row" aria-label="Attached PDF documents">
            {pendingUploads.map((p) => (
              <div key={p.tempId} className="attachment-chip">
                {p.status === "uploading" ? (
                  <Loader2 size={13} color="#38bdf8" />
                ) : (
                  <XCircle size={13} color="#f43f5e" />
                )}
                <span>
                  {p.filename} ({Math.max(1, Math.round(p.sizeBytes / 1024))} KB) —{" "}
                  {p.status === "uploading" ? `${p.progress}%` : p.error}
                </span>
                <button
                  type="button"
                  onClick={() => onDismissPending(p.tempId)}
                  style={{ background: "none", border: "none", cursor: "pointer" }}
                  aria-label={`Dismiss ${p.filename}`}
                >
                  ×
                </button>
              </div>
            ))}

            {attachedDocs.map((d) => (
              <div key={d.document_id} className="attachment-chip">
                <FileText size={13} color="#7dd3fc" />
                <span>
                  {d.filename} ({Math.max(1, Math.round(d.size_bytes / 1024))} KB, {d.page_count}p)
                </span>
                <span
                  className={`trust-badge ${
                    d.ingestion_status === "indexed"
                      ? "trust-uploaded"
                      : d.ingestion_status === "failed"
                      ? "trust-unavailable"
                      : "trust-mock"
                  }`}
                >
                  {d.ingestion_status}
                </span>
                {d.ingestion_status === "failed" && (
                  <button
                    type="button"
                    onClick={() => onRetryDoc(d.document_id)}
                    title="Retry PDF indexing"
                    style={{ background: "none", border: "none", cursor: "pointer" }}
                  >
                    <RefreshCw size={12} />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onRemoveAttachedDoc(d.document_id)}
                  aria-label={`Remove ${d.filename}`}
                  style={{ background: "none", border: "none", cursor: "pointer" }}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="composer-controls">
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <input
              ref={fileInputRef}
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
            <button
              type="button"
              className="pill-btn"
              onClick={() => fileInputRef.current?.click()}
            >
              <Paperclip size={13} />
              Attach Doc
            </button>

            <label style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
              Scope:{" "}
              <select
                aria-label="Source scope selector"
                className="workspace-select"
                value={sourceScope}
                onChange={(e) => onChangeSourceScope(e.target.value as SourceScope)}
              >
                <option value="all_sources">All Sources</option>
                <option value="pharmanex_research">PharmaNex Research</option>
                <option value="uploaded_documents">Uploaded Documents</option>
              </select>
            </label>

            <label style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
              Detail:{" "}
              <select
                aria-label="Response detail mode"
                className="workspace-select"
                value={responseMode}
                onChange={(e) => onChangeResponseMode(e.target.value as ResponseMode)}
              >
                <option value="concise">Concise</option>
                <option value="expanded">Expanded Evidence</option>
              </select>
            </label>
          </div>
        </div>

        <div className="composer-input-row">
          <textarea
            className="composer-textarea"
            aria-label="Ask PharmaNex a pharmaceutical research question"
            placeholder="Ask PharmaNex about this compound, its research, formulation or clinical evidence..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
          />
          {isStreaming ? (
            <button type="button" className="cancel-btn" onClick={onCancelStream}>
              <Square size={14} />
              Cancel
            </button>
          ) : (
            <button
              type="button"
              className="send-btn"
              disabled={!input.trim() || submitting}
              onClick={() => void handleSend()}
            >
              <Send size={14} />
              Send
            </button>
          )}
        </div>
      </div>

      {previewPdfUrl && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="PDF Report Preview">
          <div className="modal-card" style={{ width: "min(960px, 94vw)", height: "86vh", display: "flex", flexDirection: "column" }}>
            <div className="modal-header">
              <strong>Generated Research Report (PDF)</strong>
              <div style={{ display: "flex", gap: 8 }}>
                <a
                  className="pill-btn pill-btn-active"
                  style={{ textDecoration: "none" }}
                  href={previewPdfUrl}
                  download
                >
                  <Download size={13} />
                  Download
                </a>
                <button
                  type="button"
                  className="pill-btn"
                  aria-label="Close PDF preview"
                  onClick={() => setPreviewPdfUrl(null)}
                >
                  <X size={14} />
                  Close
                </button>
              </div>
            </div>
            <iframe
              title="PharmaNex Generated PDF Report"
              src={previewPdfUrl}
              style={{ flex: 1, width: "100%", border: "none", borderRadius: 8 }}
            />
          </div>
        </div>
      )}
    </section>
  );
};
