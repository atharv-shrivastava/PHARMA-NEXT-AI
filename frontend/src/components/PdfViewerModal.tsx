import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, X, AlertTriangle } from "lucide-react";
import { fetchDocumentPagePreview, getDocumentFileUrl } from "../api";
import { DocumentPagePreview } from "../types";

interface PdfViewerModalProps {
  documentId: string;
  initialPage: number;
  onClose: () => void;
}

export const PdfViewerModal: React.FC<PdfViewerModalProps> = ({
  documentId,
  initialPage,
  onClose,
}) => {
  const [page, setPage] = useState(initialPage);
  const [preview, setPreview] = useState<DocumentPagePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchDocumentPagePreview(documentId, page)
      .then((res) => {
        if (active) setPreview(res);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [documentId, page]);

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Cited PDF Page Viewer">
      <div className="modal-panel">
        <div className="modal-header">
          <div>
            <strong>{preview?.filename || "PDF Citation Inspector"}</strong>
            {preview && (
              <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
                Page {preview.page_number} of {preview.page_count} • Extraction: {preview.extraction_method} ({preview.ocr_status})
              </div>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <a
              href={getDocumentFileUrl(documentId)}
              target="_blank"
              rel="noreferrer noopener"
              className="pill-btn"
              style={{ textDecoration: "none" }}
            >
              <ExternalLink size={13} />
              Open Original PDF
            </a>
            <button type="button" className="pill-btn" onClick={onClose} aria-label="Close PDF viewer">
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="modal-body">
          {preview && preview.ocr_status !== "native_verified" && (
            <div className="mock-banner" style={{ marginBottom: 12 }}>
              <AlertTriangle size={13} style={{ verticalAlign: "middle" }} />{" "}
              OCR Status: <strong>{preview.ocr_status}</strong>. Verify numbers and tables against the original PDF.
            </div>
          )}

          {loading ? (
            <div style={{ color: "var(--text-secondary)" }}>Loading page {page}...</div>
          ) : error ? (
            <div style={{ color: "#fda4af" }}>{error}</div>
          ) : preview ? (
            <pre
              style={{
                whiteSpace: "pre-wrap",
                fontFamily: "inherit",
                fontSize: "0.88rem",
                lineHeight: 1.6,
                background: "rgba(7, 17, 26, 0.7)",
                border: "1px solid var(--border-subtle)",
                borderRadius: 10,
                padding: 14,
                margin: 0,
              }}
            >
              {preview.text}
            </pre>
          ) : null}

          {preview && (
            <div style={{ display: "flex", justifyContent: "space-between", marginTop: 14 }}>
              <button
                type="button"
                className="pill-btn"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft size={14} />
                Previous Page
              </button>
              <button
                type="button"
                className="pill-btn"
                disabled={page >= preview.page_count}
                onClick={() => setPage((p) => Math.min(preview.page_count, p + 1))}
              >
                Next Page
                <ChevronRight size={14} />
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
