import React, { useEffect, useState } from "react";
import { Atom, PlusCircle, Search, AlertCircle, UserCheck, Sun, Moon, ClipboardList, Activity, MessageSquare } from "lucide-react";
import { searchCompounds } from "../api";
import { useTheme } from "../theme";
import { CompoundSummary, UserContext } from "../types";

export type WorkspaceTab = "workspace" | "questionnaire" | "providers";

interface TopBarProps {
  selectedCompound: CompoundSummary | null;
  onSelectCompound: (compound: CompoundSummary | null) => void;
  currentUser: UserContext | null;
  demoAccounts: UserContext[];
  onSwitchUser: (userId: string) => void;
  onNewConversation: () => void;
  activeTab: WorkspaceTab;
  onChangeTab: (tab: WorkspaceTab) => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  selectedCompound,
  onSelectCompound,
  currentUser,
  demoAccounts,
  onSwitchUser,
  onNewConversation,
  activeTab,
  onChangeTab,
}) => {
  const { theme, toggleTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<CompoundSummary[]>([]);
  const [ambiguityNote, setAmbiguityNote] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(async () => {
      if (!open) return;
      setLoading(true);
      try {
        const res = await searchCompounds(query);
        setResults(res.results);
        setAmbiguityNote(res.ambiguous ? res.ambiguity_note || null : null);
      } catch {
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 180);
    return () => window.clearTimeout(timer);
  }, [query, open]);

  return (
    <header className="top-bar">
      <div className="brand">
        <div className="brand-mark" aria-hidden="true">
          <Atom size={20} />
        </div>
        <div>
          <div className="brand-title">PharmaNex</div>
          <div className="brand-subtitle">
            3D Molecular Navigation • Multi-Agent Evidence Workspace
          </div>
        </div>
      </div>

      <div className="compound-search-wrap">
        <div className="compound-search-box">
          <Search size={15} color="#94a3b8" />
          <input
            type="text"
            aria-label="Search compound by name, synonym, or registry ID"
            placeholder="Search compound (e.g. Metformin, Aspirin, Atorvastatin, PubChem)..."
            value={query}
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setOpen(true);
            }}
          />
          {selectedCompound && (
            <button
              type="button"
              className="pill-btn"
              style={{ padding: "2px 8px", fontSize: "0.72rem" }}
              onClick={() => {
                onSelectCompound(null);
                setQuery("");
              }}
            >
              {selectedCompound.canonical_name} ×
            </button>
          )}
        </div>

        {open && (
          <div className="compound-dropdown" role="listbox" aria-label="Compound search results">
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "6px 12px",
                borderBottom: "1px solid var(--border-subtle)",
                fontSize: "0.74rem",
                color: "var(--text-secondary)",
              }}
            >
              <span>{loading ? "Resolving compound identity..." : "Select validated compound entity"}</span>
              <button
                type="button"
                className="pill-btn"
                style={{ padding: "2px 8px", fontSize: "0.7rem" }}
                onClick={() => setOpen(false)}
              >
                Close
              </button>
            </div>

            {ambiguityNote && (
              <div
                style={{
                  padding: "8px 12px",
                  background: "rgba(245, 158, 11, 0.14)",
                  color: "#fde68a",
                  fontSize: "0.75rem",
                  display: "flex",
                  gap: 6,
                  alignItems: "flex-start",
                }}
              >
                <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{ambiguityNote}</span>
              </div>
            )}

            {results.length === 0 && !loading ? (
              <div style={{ padding: 12, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                No curated or live PubChem compound matched &ldquo;{query}&rdquo;.
              </div>
            ) : (
              results.map((c) => (
                <button
                  key={c.compound_id}
                  type="button"
                  className="compound-option"
                  onClick={() => {
                    onSelectCompound(c);
                    setQuery(c.canonical_name);
                    setOpen(false);
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong>{c.canonical_name}</strong>
                    <span style={{ fontSize: "0.72rem", color: "#5eead4" }}>
                      {c.formula || "Formula N/A"} • {c.resolution_status}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.74rem", color: "var(--text-secondary)" }}>
                    {c.therapeutic_class || c.structure_source}
                  </div>
                </button>
              ))
            )}
          </div>
        )}
      </div>

      <div className="top-controls">
        <nav style={{ display: "flex", gap: 4 }} aria-label="Workspace mode">
          <button
            type="button"
            className={`pill-btn ${activeTab === "workspace" ? "active" : ""}`}
            onClick={() => onChangeTab("workspace")}
          >
            <MessageSquare size={13} />
            Explorer
          </button>
          <button
            type="button"
            className={`pill-btn ${activeTab === "questionnaire" ? "active" : ""}`}
            onClick={() => onChangeTab("questionnaire")}
          >
            <ClipboardList size={13} />
            Questionnaire &amp; Report
          </button>
          <button
            type="button"
            className={`pill-btn ${activeTab === "providers" ? "active" : ""}`}
            onClick={() => onChangeTab("providers")}
          >
            <Activity size={13} />
            API Status
          </button>
        </nav>

        {demoAccounts.length > 0 && currentUser && (
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.78rem" }}>
            <UserCheck size={14} color="var(--accent-primary)" />
            <select
              aria-label="Active workspace account"
              className="workspace-select"
              value={currentUser.user_id}
              onChange={(e) => onSwitchUser(e.target.value)}
            >
              {demoAccounts.map((u) => (
                <option key={u.user_id} value={u.user_id}>
                  {u.display_name} ({u.workspace_id})
                </option>
              ))}
            </select>
          </label>
        )}

        <button type="button" className="pill-btn" onClick={onNewConversation}>
          <PlusCircle size={14} />
          New
        </button>

        <button
          type="button"
          className="theme-toggle-btn"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
          title={`Switch to ${theme === "light" ? "Dark" : "Light"} Mode`}
        >
          {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
        </button>
      </div>
    </header>
  );
};
