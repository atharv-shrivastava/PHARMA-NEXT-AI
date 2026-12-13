import React, { Component, useEffect, useRef, useState } from "react";
import { AlertCircle, Atom, Moon, PlusCircle, Search, Sun, UserCheck } from "lucide-react";
import { searchCompounds } from "../api";
import { useMoleculePhysics } from "../hooks/useMoleculePhysics";
import { useTheme } from "../theme";
import { CompoundSummary, ModuleId, UserContext } from "../types";
import { DEFAULT_PHYSICS_CONFIG, NavAtomNode, PHARMANEX_NAV_NODES } from "../types/molecule";
import { MoleculeNavCanvas } from "./MoleculeNavCanvas";
import { WorkspaceTab } from "./TopBar";

interface MolecularNavBarProps {
  activeTab: WorkspaceTab;
  selectedModule: ModuleId;
  onNavigate: (tab: WorkspaceTab, module?: ModuleId) => void;
  selectedCompound: CompoundSummary | null;
  onSelectCompound: (compound: CompoundSummary | null) => void;
  currentUser: UserContext | null;
  demoAccounts: UserContext[];
  onSwitchUser: (userId: string) => void;
  onNewConversation: () => void;
}

class CanvasErrorBoundary extends Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

function canUseWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl") || c.getContext("experimental-webgl")));
  } catch {
    return false;
  }
}

export const MolecularNavBar: React.FC<MolecularNavBarProps> = ({
  activeTab,
  selectedModule,
  onNavigate,
  selectedCompound,
  onSelectCompound,
  currentUser,
  demoAccounts,
  onSwitchUser,
  onNewConversation,
}) => {
  const { theme, toggleTheme } = useTheme();
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [hasWebGL] = useState<boolean>(() => canUseWebGL());
  const navButtonRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // Compound search state
  const searchWrapRef = useRef<HTMLDivElement | null>(null);
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<CompoundSummary[]>([]);
  const [ambiguityNote, setAmbiguityNote] = useState<string | null>(null);

  useEffect(() => {
    const onDocMouseDown = (e: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocMouseDown);
    return () => document.removeEventListener("mousedown", onDocMouseDown);
  }, []);

  const reducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const activeNavId =
    activeTab === "questionnaire"
      ? "questionnaire"
      : activeTab === "providers"
      ? "providers"
      : selectedModule;

  const { edges, buffersRef, stepPhysics, setPointerWorld, triggerPulse } = useMoleculePhysics(
    PHARMANEX_NAV_NODES,
    DEFAULT_PHYSICS_CONFIG,
    Boolean(reducedMotion)
  );

  useEffect(() => {
    const timer = window.setTimeout(async () => {
      if (!searchOpen) return;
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
  }, [query, searchOpen]);

  const handleActivateNode = (node: NavAtomNode) => {
    triggerPulse(node.id);
    onNavigate(node.routeTarget.tab, node.routeTarget.module);
  };

  const handleKeyDown = (e: React.KeyboardEvent, index: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      const next = (index + 1) % PHARMANEX_NAV_NODES.length;
      navButtonRefs.current[next]?.focus();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      const prev = (index - 1 + PHARMANEX_NAV_NODES.length) % PHARMANEX_NAV_NODES.length;
      navButtonRefs.current[prev]?.focus();
    }
  };

  const hoveredNode = PHARMANEX_NAV_NODES.find((n) => n.id === hoveredId) || null;

  const fallback2DBar = (
    <svg viewBox="-8.4 -0.65 16.8 1.3" style={{ width: "100%", height: "100%" }} aria-hidden="true">
      {edges.map((edge) => {
        const a = PHARMANEX_NAV_NODES[edge.fromIndex];
        const b = PHARMANEX_NAV_NODES[edge.toIndex];
        return (
          <line
            key={edge.id}
            x1={a.restPosition[0]}
            y1={-a.restPosition[1]}
            x2={b.restPosition[0]}
            y2={-b.restPosition[1]}
            stroke="var(--border-active)"
            strokeWidth="0.06"
          />
        );
      })}
      {PHARMANEX_NAV_NODES.map((n) => (
        <circle
          key={n.id}
          cx={n.restPosition[0]}
          cy={-n.restPosition[1]}
          r={n.id === activeNavId ? n.atomRadius * 1.15 : n.atomRadius}
          fill={theme === "light" ? n.color : n.darkColor}
        />
      ))}
    </svg>
  );

  return (
    <header className="mol-header-shell">
      {/* Compact Utility Bar */}
      <div className="top-bar" style={{ position: "relative", zIndex: 80, borderBottom: "none", paddingBottom: 6 }}>
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <Atom size={19} />
          </div>
          <div>
            <div className="brand-title">PharmaNex AI</div>
            <div className="brand-subtitle">
              Pharmaceutical Molecular Intelligence &amp; Multi-Agent Lab
            </div>
          </div>
        </div>

        <div className="compound-search-wrap" ref={searchWrapRef}>
          <div className="compound-search-box">
            <Search size={15} color="var(--text-secondary)" />
            <input
              type="text"
              aria-label="Search compound by name, synonym, or registry ID"
              placeholder="Search compound (Metformin, Caffeine, Aspirin, Ibuprofen)..."
              value={query}
              onFocus={() => setSearchOpen(true)}
              onChange={(e) => {
                setQuery(e.target.value);
                setSearchOpen(true);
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

          {searchOpen && (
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
                <span>{loading ? "Resolving compound identity..." : "Select validated compound"}</span>
                <button
                  type="button"
                  className="pill-btn"
                  style={{ padding: "2px 8px", fontSize: "0.7rem" }}
                  onClick={() => setSearchOpen(false)}
                >
                  Close
                </button>
              </div>

              {ambiguityNote && (
                <div className="mock-banner" style={{ margin: 8, display: "flex", gap: 6 }}>
                  <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{ambiguityNote}</span>
                </div>
              )}

              {results.length === 0 && !loading ? (
                <div style={{ padding: 12, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                  No curated or PubChem compound matched &ldquo;{query}&rdquo;.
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
                      setSearchOpen(false);
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>{c.canonical_name}</strong>
                      <span style={{ fontSize: "0.72rem", color: "var(--accent-primary)" }}>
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
      </div>

      {/* Suspended Living 3D Molecular Navigation Dock (~84px visual footprint) */}
      <div className="mol-nav-dock">
        <div className="mol-nav-canvas-layer">
          {hasWebGL ? (
            <CanvasErrorBoundary fallback={fallback2DBar}>
              <MoleculeNavCanvas
                nodes={PHARMANEX_NAV_NODES}
                edges={edges}
                buffersRef={buffersRef}
                stepPhysics={stepPhysics}
                setPointerWorld={setPointerWorld}
                hoveredId={hoveredId}
                activeId={activeNavId}
                theme={theme}
                onHoverNode={setHoveredId}
                onSelectNode={handleActivateNode}
              />
            </CanvasErrorBoundary>
          ) : (
            fallback2DBar
          )}
        </div>

        {/* Accessible Primary <nav> HUD Labels synced to atoms */}
        <nav aria-label="Primary" className="mol-nav-labels">
          {PHARMANEX_NAV_NODES.map((node, idx) => {
            const isActive = node.id === activeNavId;
            const isHovered = node.id === hoveredId;
            return (
              <button
                key={node.id}
                ref={(el) => {
                  navButtonRefs.current[idx] = el;
                }}
                type="button"
                className={`mol-nav-btn ${isActive ? "active" : ""} ${isHovered ? "hovered" : ""}`}
                aria-current={isActive ? "page" : undefined}
                title={node.description}
                onMouseEnter={() => setHoveredId(node.id)}
                onMouseLeave={() => setHoveredId(null)}
                onFocus={() => setHoveredId(node.id)}
                onBlur={() => setHoveredId(null)}
                onClick={() => handleActivateNode(node)}
                onKeyDown={(e) => handleKeyDown(e, idx)}
              >
                <span
                  className="mol-elem-badge"
                  style={{
                    borderColor: theme === "light" ? node.color : node.darkColor,
                    color: theme === "light" ? node.color : node.darkColor,
                  }}
                >
                  {node.elementSymbol}
                </span>
                <span>{node.label}</span>
              </button>
            );
          })}
        </nav>

        {hoveredNode && (
          <div className="mol-nav-subtitle" role="status">
            <strong>{hoveredNode.elementSymbol}#{hoveredNode.atomicNumber} {hoveredNode.label}:</strong>{" "}
            {hoveredNode.description}
          </div>
        )}
      </div>
    </header>
  );
};
