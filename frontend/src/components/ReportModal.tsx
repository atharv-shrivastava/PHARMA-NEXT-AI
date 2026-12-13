import React from "react";
import { Download, X, AlertTriangle } from "lucide-react";
import { getReportPdfUrl } from "../api";
import { ReportDetail } from "../types";

interface ReportModalProps {
  report: ReportDetail;
  onClose: () => void;
}

export const ReportModal: React.FC<ReportModalProps> = ({ report, onClose }) => {
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="PharmaNex Research Report">
      <div className="modal-panel">
        <div className="modal-header">
          <div>
            <strong>{report.title}</strong>
            <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
              Report {report.report_id} • v{report.version} • Generated {report.generated_at.slice(0, 19)} UTC
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <a
              href={getReportPdfUrl(report.report_id)}
              download={`PharmaNex_Report_${report.report_id}.pdf`}
              className="send-btn"
              style={{ textDecoration: "none", padding: "6px 12px", fontSize: "0.8rem" }}
            >
              <Download size={14} />
              Export Branded PDF
            </a>
            <button type="button" className="pill-btn" onClick={onClose} aria-label="Close report">
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="modal-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {report.mock_warnings.length > 0 && (
            <div className="mock-banner">
              <AlertTriangle size={13} style={{ verticalAlign: "middle" }} />{" "}
              <strong>SAMPLE / MOCK NOTICE:</strong> {report.mock_warnings.join(" ")}
            </div>
          )}

          <div className="record-card">
            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
              <strong>Compound:</strong> {String(report.compound_context?.compound_name || "General")}
            </div>
            <div style={{ fontSize: "0.86rem" }}>
              <strong>Question:</strong> {report.question}
            </div>
          </div>

          <div>
            <h4 style={{ margin: "0 0 6px", color: "#5eead4" }}>Executive Summary</h4>
            <p style={{ margin: 0, fontSize: "0.86rem", lineHeight: 1.55, whiteSpace: "pre-wrap" }}>
              {report.executive_summary}
            </p>
          </div>

          <div>
            <h4 style={{ margin: "0 0 6px", color: "#5eead4" }}>Scope &amp; Agents Executed</h4>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {report.scope_and_sources.map((s) => (
                <span key={s.agent_name} className="lifecycle-badge" style={{ fontSize: "0.74rem" }}>
                  {s.agent_name}: {s.status} ({s.source_count} records, {s.duration_ms}ms)
                </span>
              ))}
            </div>
          </div>

          {report.conflicts.length > 0 && (
            <div>
              <h4 style={{ margin: "0 0 6px", color: "#fcd34d" }}>Conflicts &amp; Divergences</h4>
              {report.conflicts.map((c, idx) => (
                <div key={idx} className="record-card" style={{ marginBottom: 6 }}>
                  <strong>{c.topic}</strong>
                  <div style={{ fontSize: "0.82rem" }}>{c.description}</div>
                </div>
              ))}
            </div>
          )}

          <div>
            <h4 style={{ margin: "0 0 6px", color: "#5eead4" }}>
              Evidence Table ({report.evidence_table.length})
            </h4>
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.78rem" }}>
                <thead>
                  <tr style={{ background: "rgba(20,184,166,0.16)" }}>
                    <th style={{ padding: 6, textAlign: "left", border: "1px solid var(--border-subtle)" }}>Citation</th>
                    <th style={{ padding: 6, textAlign: "left", border: "1px solid var(--border-subtle)" }}>Trust</th>
                    <th style={{ padding: 6, textAlign: "left", border: "1px solid var(--border-subtle)" }}>Published</th>
                    <th style={{ padding: 6, textAlign: "left", border: "1px solid var(--border-subtle)" }}>Claim</th>
                  </tr>
                </thead>
                <tbody>
                  {report.evidence_table.map((ev) => (
                    <tr key={ev.evidence_id}>
                      <td style={{ padding: 6, border: "1px solid var(--border-subtle)" }}>{ev.citation}</td>
                      <td style={{ padding: 6, border: "1px solid var(--border-subtle)" }}>
                        <span className={`trust-badge trust-${ev.data_status}`}>{ev.data_status}</span>
                      </td>
                      <td style={{ padding: 6, border: "1px solid var(--border-subtle)" }}>{ev.published_at}</td>
                      <td style={{ padding: 6, border: "1px solid var(--border-subtle)" }}>{ev.claim}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <h4 style={{ margin: "0 0 6px", color: "#94a3b8" }}>Limitations &amp; Gaps</h4>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
              {report.limitations_and_gaps.map((g, i) => (
                <li key={i}>{g}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
};
