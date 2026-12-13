import type { ModuleId } from "../types";
import type { WorkspaceTab } from "../components/TopBar";

export interface NavAtomNode {
  id: string;
  label: string;
  href: string;
  routeTarget: {
    tab: WorkspaceTab;
    module?: ModuleId;
  };
  elementSymbol: string;
  atomicNumber: number;
  atomRadius: number;
  color: string;
  darkColor: string;
  restPosition: [number, number, number];
  bondsTo: string[];
  description: string;
}

export interface NavBondEdge {
  id: string;
  fromIndex: number;
  toIndex: number;
  fromId: string;
  toId: string;
  restLength: number;
  order: 1 | 2;
}

export interface PhysicsConfig {
  stiffness: number;         // Rest-position spring constant k
  damping: number;           // Velocity damping d
  bondStiffness: number;     // Distance-preserving covalent coupling k_bond
  mass: number;              // Atom mass m
  pointerRadius: number;     // Cursor field influence radius (world units)
  pointerStrength: number;   // Cursor attraction/tilt force strength
  scrollImpulseScale: number;// Scroll velocity -> molecular shear multiplier
  ambientAmplitude: number;  // Idle harmonic breathing amplitude
  ambientFrequency: number;  // Idle breathing angular frequency
}

export const DEFAULT_PHYSICS_CONFIG: PhysicsConfig = {
  stiffness: 42.0,
  damping: 7.4,
  bondStiffness: 28.0,
  mass: 1.0,
  pointerRadius: 2.35,
  pointerStrength: 5.5,
  scrollImpulseScale: 0.0028,
  ambientAmplitude: 0.022,
  ambientFrequency: 1.45,
};

/**
 * Coherent molecular assembly topology spanning the top PharmaNex navigation bar.
 * Connects workspace views + all 6 specialist research modules via covalent-inspired bonds.
 */
export const PHARMANEX_NAV_NODES: NavAtomNode[] = [
  {
    id: "workspace",
    label: "Explorer",
    href: "#explorer",
    routeTarget: { tab: "workspace" },
    elementSymbol: "Ex",
    atomicNumber: 6,
    atomRadius: 0.34,
    color: "#0d9488",
    darkColor: "#22d3ee",
    restPosition: [-7.2, 0.08, 0.0],
    bondsTo: ["clinical_trials", "internal_knowledge"],
    description: "3D Molecule Explorer & AI Research Chat",
  },
  {
    id: "clinical_trials",
    label: "Trials",
    href: "#clinical-trials",
    routeTarget: { tab: "workspace", module: "clinical_trials" },
    elementSymbol: "Ct",
    atomicNumber: 7,
    atomRadius: 0.3,
    color: "#0f766e",
    darkColor: "#14b8a6",
    restPosition: [-5.4, -0.22, 0.14],
    bondsTo: ["workspace", "research"],
    description: "ClinicalTrials.gov API v2 Studies",
  },
  {
    id: "research",
    label: "Literature",
    href: "#literature",
    routeTarget: { tab: "workspace", module: "research" },
    elementSymbol: "Sr",
    atomicNumber: 8,
    atomRadius: 0.31,
    color: "#2563eb",
    darkColor: "#38bdf8",
    restPosition: [-3.6, 0.24, -0.1],
    bondsTo: ["clinical_trials", "patents"],
    description: "PubMed, Europe PMC, Crossref, OpenAlex & NIH",
  },
  {
    id: "patents",
    label: "Patents",
    href: "#patents",
    routeTarget: { tab: "workspace", module: "patents" },
    elementSymbol: "Pt",
    atomicNumber: 15,
    atomRadius: 0.29,
    color: "#d97706",
    darkColor: "#f59e0b",
    restPosition: [-1.8, -0.2, 0.12],
    bondsTo: ["research", "market"],
    description: "EPO OPS & Europe PMC Patent Intelligence",
  },
  {
    id: "market",
    label: "Market",
    href: "#market",
    routeTarget: { tab: "workspace", module: "market" },
    elementSymbol: "Mk",
    atomicNumber: 16,
    atomRadius: 0.29,
    color: "#ea580c",
    darkColor: "#fb923c",
    restPosition: [0.0, 0.24, -0.08],
    bondsTo: ["patents", "supply_chain"],
    description: "OpenFDA Drugs@FDA & Commercial Context",
  },
  {
    id: "supply_chain",
    label: "Supply",
    href: "#supply-chain",
    routeTarget: { tab: "workspace", module: "supply_chain" },
    elementSymbol: "Sc",
    atomicNumber: 17,
    atomRadius: 0.29,
    color: "#7c3aed",
    darkColor: "#a78bfa",
    restPosition: [1.8, -0.22, 0.1],
    bondsTo: ["market", "internal_knowledge"],
    description: "UN Comtrade HS Flows & OpenFDA NDC",
  },
  {
    id: "internal_knowledge",
    label: "Documents",
    href: "#documents",
    routeTarget: { tab: "workspace", module: "internal_knowledge" },
    elementSymbol: "Dk",
    atomicNumber: 9,
    atomRadius: 0.3,
    color: "#059669",
    darkColor: "#34d399",
    restPosition: [3.6, 0.22, -0.12],
    bondsTo: ["supply_chain", "workspace", "questionnaire"],
    description: "Uploaded PDFs, TXT, DOCX & OCR RAG",
  },
  {
    id: "questionnaire",
    label: "Report PDF",
    href: "#questionnaire",
    routeTarget: { tab: "questionnaire" },
    elementSymbol: "Rp",
    atomicNumber: 11,
    atomRadius: 0.34,
    color: "#0284c7",
    darkColor: "#60a5fa",
    restPosition: [5.4, -0.18, 0.14],
    bondsTo: ["internal_knowledge", "providers"],
    description: "76-Question Research & 15-Section PDF Report",
  },
  {
    id: "providers",
    label: "API Status",
    href: "#api-status",
    routeTarget: { tab: "providers" },
    elementSymbol: "Ap",
    atomicNumber: 14,
    atomRadius: 0.3,
    color: "#4f46e5",
    darkColor: "#818cf8",
    restPosition: [7.2, 0.12, 0.0],
    bondsTo: ["questionnaire"],
    description: "13 Live Biomedical & Regulatory Endpoints",
  },
];

export function buildBondEdges(nodes: NavAtomNode[]): NavBondEdge[] {
  const indexById = new Map<string, number>();
  nodes.forEach((n, idx) => indexById.set(n.id, idx));
  const seen = new Set<string>();
  const edges: NavBondEdge[] = [];

  nodes.forEach((node, i) => {
    node.bondsTo.forEach((targetId) => {
      const j = indexById.get(targetId);
      if (j === undefined || j === i) return;
      const a = Math.min(i, j);
      const b = Math.max(i, j);
      const key = `${a}-${b}`;
      if (seen.has(key)) return;
      seen.add(key);

      const p1 = nodes[a].restPosition;
      const p2 = nodes[b].restPosition;
      const restLength = Math.hypot(p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]);
      edges.push({
        id: `bond-${nodes[a].id}-${nodes[b].id}`,
        fromIndex: a,
        toIndex: b,
        fromId: nodes[a].id,
        toId: nodes[b].id,
        restLength,
        order: (a + b) % 3 === 0 ? 2 : 1,
      });
    });
  });

  return edges;
}
